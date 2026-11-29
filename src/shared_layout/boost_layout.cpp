#include "layout.h"

#include <boost/interprocess/offset_ptr.hpp>

#include <cstring>
#include <limits>
#include <new>
#include <numeric>
#include <stdexcept>
#include <type_traits>

namespace rpcbench::shared_layout {
namespace {

enum class Layout : std::uint32_t { rows = 1, columns = 2 };

struct alignas(std::uint64_t) Header {
    Shape shape;
    Layout layout;
    std::uint32_t reserved{};
};

struct CounterRow {
    std::uint64_t id;
    std::uint64_t value;
};

struct PayloadRow {
    std::uint64_t id;
    std::uint64_t value;
    boost::interprocess::offset_ptr<char> payload;
    std::uint32_t length;
    std::uint32_t capacity;
};

class Image {
public:
    explicit Image(std::span<std::uint8_t> bytes) : bytes_(bytes)
    {
    }

    template <typename T>
    std::span<T> Take(std::size_t count)
    {
        if (count > (bytes_.size() - position_) / sizeof(T)) {
            throw std::runtime_error("Boost layout exceeds the image extent");
        }
        auto *start = bytes_.data() + position_;
        if (reinterpret_cast<std::uintptr_t>(start) % alignof(T) != 0) {
            throw std::runtime_error("Boost layout image is misaligned");
        }
        position_ += count * sizeof(T);
        return { reinterpret_cast<T *>(start), count };
    }

    std::size_t Used() const
    {
        return position_;
    }

private:
    std::span<std::uint8_t> bytes_;
    std::size_t position_{};
};

void CheckShape(Shape shape)
{
    if (shape.rows == 0 || shape.max_payload > std::numeric_limits<std::uint32_t>::max() - kGrowthBytes) {
        throw std::invalid_argument("invalid Boost layout shape");
    }
}

void OpenHeader(Image &image, Shape shape, Layout layout)
{
    CheckShape(shape);
    const auto &header = image.Take<Header>(1).front();
    if (header.shape.rows != shape.rows || header.shape.max_payload != shape.max_payload || header.layout != layout) {
        throw std::runtime_error("unexpected Boost layout shape or encoding");
    }
}

void FillPayload(std::span<char> payload, std::uint32_t row)
{
    for (std::uint32_t offset = 0; offset < payload.size(); ++offset) {
        payload[offset] = static_cast<char>(PayloadByte(row, offset));
    }
}

template <typename Row>
class RowsView final : public View {
public:
    explicit RowsView(std::span<Row> rows) : rows_(rows)
    {
    }

    Record Read(std::uint32_t index) const override
    {
        const auto &row = rows_[index];
        if constexpr (std::is_same_v<Row, PayloadRow>) {
            return { row.id, row.value, { row.payload.get(), row.length } };
        }
        return { row.id, row.value, {} };
    }

    std::uint64_t Scan() const override
    {
        std::uint64_t sum = 0;
        for (const auto &row : rows_) {
            sum += row.value;
        }
        return sum;
    }

    void Update(std::uint32_t index, std::uint64_t value, std::uint8_t first_byte) override
    {
        auto &row = rows_[index];
        row.value = value;
        if constexpr (std::is_same_v<Row, PayloadRow>) {
            *row.payload = static_cast<char>(first_byte);
        }
    }

    Growth Grow(std::uint32_t index) override
    {
        if constexpr (std::is_same_v<Row, PayloadRow>) {
            auto &row = rows_[index];
            if (row.capacity - row.length >= kGrowthBytes) {
                std::memset(row.payload.get() + row.length, kGrowthByte, kGrowthBytes);
                row.length += kGrowthBytes;
                return { true, 0, 0 };
            }
        }
        return {};
    }

private:
    std::span<Row> rows_;
};

class ColumnsView final : public View {
public:
    ColumnsView(std::span<std::uint64_t> ids, std::span<std::uint64_t> values, std::span<std::uint32_t> offsets,
                std::span<char> payload)
        : ids_(ids), values_(values), offsets_(offsets), payload_(payload)
    {
    }

    Record Read(std::uint32_t row) const override
    {
        std::string_view bytes;
        if (!offsets_.empty()) {
            bytes = { payload_.data() + offsets_[row], offsets_[row + 1] - offsets_[row] };
        }
        return { ids_[row], values_[row], bytes };
    }

    std::uint64_t Scan() const override
    {
        return std::accumulate(values_.begin(), values_.end(), std::uint64_t{ 0 });
    }

    void Update(std::uint32_t row, std::uint64_t value, std::uint8_t first_byte) override
    {
        values_[row] = value;
        if (!offsets_.empty()) {
            payload_[offsets_[row]] = static_cast<char>(first_byte);
        }
    }

    Growth Grow(std::uint32_t row) override
    {
        if (offsets_.empty() || payload_.size() - offsets_.back() < kGrowthBytes) {
            return {};
        }
        const auto end = offsets_[row + 1];
        const auto tail_bytes = offsets_.back() - end;
        auto *tail = payload_.data() + end;
        std::memmove(tail + kGrowthBytes, tail, tail_bytes);
        std::memset(tail, kGrowthByte, kGrowthBytes);
        for (auto &offset : offsets_.subspan(row + 1)) {
            offset += kGrowthBytes;
        }
        return { true, tail_bytes, static_cast<std::uint32_t>(ids_.size()) - row };
    }

private:
    std::span<std::uint64_t> ids_;
    std::span<std::uint64_t> values_;
    std::span<std::uint32_t> offsets_;
    std::span<char> payload_;
};

// The final offset represents used payload bytes. The image separately reserves one growth.
std::uint32_t AddLength(std::uint32_t offset, std::uint32_t length)
{
    if (length > std::numeric_limits<std::uint32_t>::max() - kGrowthBytes - offset) {
        throw std::runtime_error("Boost packed payload exceeds uint32 offsets");
    }
    return offset + length;
}

std::size_t OffsetCount(Shape shape)
{
    return shape.max_payload == 0 ? 0 : static_cast<std::size_t>(shape.rows) + 1;
}

}  // namespace

std::size_t BuildBoostRows(std::span<std::uint8_t> bytes, Shape shape)
{
    return BuildPreparedBoostRows(bytes, shape, {});
}

std::size_t BuildPreparedBoostRows(std::span<std::uint8_t> bytes, Shape shape, std::span<const Record> records,
                                   std::size_t *temporary_peak)
{
    if (temporary_peak)
        *temporary_peak = 0;
    if (!records.empty()) {
        if (records.size() != shape.rows) {
            throw std::invalid_argument("prepared row count does not match shape");
        }
        for (std::uint32_t row = 0; row < shape.rows; ++row) {
            if (records[row].payload.size() != PayloadLength(shape, row)) {
                throw std::invalid_argument("prepared payload length does not match shape");
            }
        }
    }

    CheckShape(shape);
    Image image(bytes);
    new (image.Take<Header>(1).data()) Header{ shape, Layout::rows };
    if (shape.max_payload == 0) {
        auto rows = image.Take<CounterRow>(shape.rows);
        for (std::uint32_t row = 0; row < shape.rows; ++row) {
            new (&rows[row]) CounterRow{ (records.empty() ? IdAt(row) : records[row].id),
                                         (records.empty() ? ValueAt(row) : records[row].value) };
        }
    } else {
        auto rows = image.Take<PayloadRow>(shape.rows);
        for (std::uint32_t row = 0; row < shape.rows; ++row) {
            const auto length = PayloadLength(shape, row);
            auto slot = image.Take<char>(length + kGrowthBytes);
            if (records.empty()) {
                FillPayload(slot.first(length), row);
            } else {
                std::memcpy(slot.first(length).data(), records[row].payload.data(), length);
            }
            std::memset(slot.data() + length, 0, kGrowthBytes);
            new (&rows[row])
                PayloadRow{ (records.empty() ? IdAt(row) : records[row].id),
                            (records.empty() ? ValueAt(row) : records[row].value),
                            boost::interprocess::offset_ptr<char>(slot.data()), length, length + kGrowthBytes };
        }
    }
    return image.Used();
}

std::unique_ptr<View> OpenBoostRows(std::span<std::uint8_t> bytes, Shape shape)
{
    Image image(bytes);
    OpenHeader(image, shape, Layout::rows);
    if (shape.max_payload == 0) {
        auto rows = image.Take<CounterRow>(shape.rows);
        if (image.Used() != bytes.size()) {
            throw std::runtime_error("unexpected trailing bytes in Boost row image");
        }
        return std::make_unique<RowsView<CounterRow>>(rows);
    }
    auto rows = image.Take<PayloadRow>(shape.rows);
    for (std::uint32_t row = 0; row < shape.rows; ++row) {
        const auto length = PayloadLength(shape, row);
        const auto slot = image.Take<char>(length + kGrowthBytes);
        const auto &stored = rows[row];
        if (stored.payload.get() != slot.data() || stored.capacity != slot.size()
            || (stored.length != length && stored.length != slot.size())) {
            throw std::runtime_error("invalid Boost row payload slot");
        }
    }
    if (image.Used() != bytes.size()) {
        throw std::runtime_error("unexpected trailing bytes in Boost row image");
    }
    return std::make_unique<RowsView<PayloadRow>>(rows);
}

std::size_t BuildBoostColumns(std::span<std::uint8_t> bytes, Shape shape)
{
    return BuildPreparedBoostColumns(bytes, shape, {});
}

std::size_t BuildPreparedBoostColumns(std::span<std::uint8_t> bytes, Shape shape, std::span<const Record> records,
                                      std::size_t *temporary_peak)
{
    if (temporary_peak)
        *temporary_peak = 0;
    if (!records.empty()) {
        if (records.size() != shape.rows) {
            throw std::invalid_argument("prepared row count does not match shape");
        }
        for (std::uint32_t row = 0; row < shape.rows; ++row) {
            if (records[row].payload.size() != PayloadLength(shape, row)) {
                throw std::invalid_argument("prepared payload length does not match shape");
            }
        }
    }

    CheckShape(shape);
    Image image(bytes);
    new (image.Take<Header>(1).data()) Header{ shape, Layout::columns };
    auto ids = image.Take<std::uint64_t>(shape.rows);
    auto values = image.Take<std::uint64_t>(shape.rows);
    auto offsets = image.Take<std::uint32_t>(OffsetCount(shape));
    for (std::uint32_t row = 0; row < shape.rows; ++row) {
        new (&ids[row]) std::uint64_t{ (records.empty() ? IdAt(row) : records[row].id) };
        new (&values[row]) std::uint64_t{ (records.empty() ? ValueAt(row) : records[row].value) };
    }
    if (!offsets.empty()) {
        std::uint32_t offset = 0;
        new (&offsets.front()) std::uint32_t{ offset };
        for (std::uint32_t row = 0; row < shape.rows; ++row) {
            const auto length = PayloadLength(shape, row);
            offset = AddLength(offset, length);
            if (records.empty()) {
                FillPayload(image.Take<char>(length), row);
            } else {
                std::memcpy(image.Take<char>(length).data(), records[row].payload.data(), length);
            }
            new (&offsets[row + 1]) std::uint32_t{ offset };
        }
        auto tail = image.Take<char>(kGrowthBytes);
        std::memset(tail.data(), 0, tail.size());
    }
    return image.Used();
}

std::unique_ptr<View> OpenBoostColumns(std::span<std::uint8_t> bytes, Shape shape)
{
    Image image(bytes);
    OpenHeader(image, shape, Layout::columns);
    auto ids = image.Take<std::uint64_t>(shape.rows);
    auto values = image.Take<std::uint64_t>(shape.rows);
    auto offsets = image.Take<std::uint32_t>(OffsetCount(shape));
    std::span<char> payload;
    if (!offsets.empty()) {
        if (offsets.front() != 0) {
            throw std::runtime_error("invalid Boost packed offset origin");
        }
        std::uint32_t initial_bytes = 0;
        for (std::uint32_t row = 0; row < shape.rows; ++row) {
            const auto length = PayloadLength(shape, row);
            const auto width = offsets[row + 1] - offsets[row];
            if (offsets[row + 1] < offsets[row] || (width != length && width != length + kGrowthBytes)) {
                throw std::runtime_error("invalid Boost packed payload offsets");
            }
            initial_bytes = AddLength(initial_bytes, length);
        }
        payload = image.Take<char>(initial_bytes + kGrowthBytes);
        if (offsets.back() > payload.size()) {
            throw std::runtime_error("Boost packed payload exceeds its capacity");
        }
    }
    if (image.Used() != bytes.size()) {
        throw std::runtime_error("unexpected trailing bytes in Boost column image");
    }
    return std::make_unique<ColumnsView>(ids, values, offsets, payload);
}

}  // namespace rpcbench::shared_layout

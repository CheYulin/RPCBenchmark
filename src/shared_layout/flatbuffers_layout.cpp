#include "shared_layout/layout.h"
#include "records_generated.h"

#include <cstdint>
#include <algorithm>
#include <cstring>
#include <stdexcept>
#include <vector>

namespace rpcbench::shared_layout {
namespace {

class FlatbuffersView final : public View {
public:
    FlatbuffersView(std::span<std::uint8_t> bytes, Shape shape)
    {
        flatbuffers::Verifier verifier(bytes.data(), bytes.size());
        if (!fbs::VerifyImageBuffer(verifier)) {
            throw std::runtime_error("Invalid FlatBuffers image");
        }
        auto *image = fbs::GetMutableImage(bytes.data());
        if (shape.max_payload == 0) {
            counters_ = image->mutable_counters();
            if (counters_ == nullptr || counters_->size() != shape.rows || image->events() != nullptr) {
                throw std::runtime_error("Unexpected FlatBuffers counter shape");
            }
        } else {
            events_ = image->mutable_events();
            if (events_ == nullptr || events_->size() != shape.rows || image->counters() != nullptr) {
                throw std::runtime_error("Unexpected FlatBuffers event shape");
            }
        }
    }

    Record Read(std::uint32_t row) const override
    {
        if (counters_ != nullptr) {
            const auto *counter = counters_->Get(row);
            return { counter->id(), counter->value(), {} };
        }
        const auto *event = events_->Get(row);
        const auto *payload = event->payload();
        return { event->id(), event->value(), { reinterpret_cast<const char *>(payload->data()), payload->size() } };
    }

    std::uint64_t Scan() const override
    {
        std::uint64_t sum = 0;
        if (counters_ != nullptr) {
            for (const auto *counter : *counters_) {
                sum += counter->value();
            }
        } else {
            for (const auto *event : *events_) {
                sum += event->value();
            }
        }
        return sum;
    }

    void Update(std::uint32_t row, std::uint64_t value, std::uint8_t first_byte) override
    {
        if (counters_ != nullptr) {
            counters_->GetMutableObject(row)->mutate_value(value);
            return;
        }
        auto *event = events_->GetMutableObject(row);
        if (!event->mutate_value(value)) {
            throw std::runtime_error("FlatBuffers event has no stored value field");
        }
        auto *payload = event->mutable_payload();
        if (payload->size() != 0) {
            payload->Mutate(0, first_byte);
        }
    }

private:
    flatbuffers::Vector<const fbs::Counter *> *counters_ = nullptr;
    flatbuffers::Vector<flatbuffers::Offset<fbs::Event>> *events_ = nullptr;
};

class BuilderBufferAccounting final : public flatbuffers::Allocator {
public:
    std::uint8_t *allocate(std::size_t size) override
    {
        auto *bytes = new std::uint8_t[size];
        active_ += size;
        peak = std::max(peak, active_);
        return bytes;
    }
    void deallocate(std::uint8_t *bytes, std::size_t size) override
    {
        delete[] bytes;
        active_ -= size;
    }
    std::size_t peak{};

private:
    std::size_t active_{};
};

}  // namespace

std::size_t BuildFlatbuffers(std::span<std::uint8_t> bytes, Shape shape)
{
    return BuildPreparedFlatbuffers(bytes, shape, {});
}

std::size_t BuildPreparedFlatbuffers(std::span<std::uint8_t> bytes, Shape shape, std::span<const Record> records,
                                     std::size_t *temporary_peak)
{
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

    BuilderBufferAccounting accounting;
    flatbuffers::FlatBufferBuilder builder(1024, temporary_peak ? &accounting : nullptr);
    builder.ForceDefaults(true);
    flatbuffers::Offset<fbs::Image> image;
    if (shape.max_payload == 0) {
        std::vector<fbs::Counter> counters;
        counters.reserve(shape.rows);
        for (std::uint32_t row = 0; row < shape.rows; ++row) {
            counters.emplace_back((records.empty() ? IdAt(row) : records[row].id),
                                  (records.empty() ? ValueAt(row) : records[row].value));
        }
        image = fbs::CreateImage(builder, builder.CreateVectorOfStructs(counters), {});
    } else {
        std::vector<flatbuffers::Offset<fbs::Event>> events;
        events.reserve(shape.rows);
        std::vector<std::uint8_t> payload(records.empty() ? shape.max_payload : 0);
        for (std::uint32_t row = 0; row < shape.rows; ++row) {
            const auto length = PayloadLength(shape, row);
            if (records.empty()) {
                for (std::uint32_t i = 0; i < length; ++i) {
                    payload[i] = PayloadByte(row, i);
                }
            }
            const auto data = builder.CreateVector(
                records.empty() ? payload.data() : reinterpret_cast<const std::uint8_t *>(records[row].payload.data()),
                length);
            events.push_back(fbs::CreateEvent(builder, (records.empty() ? IdAt(row) : records[row].id),
                                              (records.empty() ? ValueAt(row) : records[row].value), data));
        }
        image = fbs::CreateImage(builder, {}, builder.CreateVector(events));
    }
    fbs::FinishImageBuffer(builder, image);
    const auto size = builder.GetSize();
    if (size > bytes.size()) {
        throw std::runtime_error("FlatBuffers image exceeds shared region capacity");
    }
    std::memcpy(bytes.data(), builder.GetBufferPointer(), size);
    if (temporary_peak)
        *temporary_peak = accounting.peak;
    return size;
}

std::unique_ptr<View> OpenFlatbuffers(std::span<std::uint8_t> bytes, Shape shape)
{
    return std::make_unique<FlatbuffersView>(bytes, shape);
}

}  // namespace rpcbench::shared_layout

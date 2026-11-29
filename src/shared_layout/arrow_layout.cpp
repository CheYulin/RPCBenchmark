#include "shared_layout/layout.h"

#include <arrow/api.h>
#include <arrow/io/memory.h>
#include <arrow/ipc/api.h>

#include <cstdint>
#include <cstring>
#include <numeric>
#include <stdexcept>
#include <utility>
#include <vector>

namespace rpcbench::shared_layout {
namespace {

void Check(const arrow::Status &status)
{
    if (!status.ok()) {
        throw std::runtime_error(status.ToString());
    }
}

template <class T>
T Unwrap(arrow::Result<T> result)
{
    Check(result.status());
    return std::move(result).ValueOrDie();
}

const std::shared_ptr<arrow::Schema> &Schema(Shape shape)
{
    static const auto counters = arrow::schema({
        arrow::field("id", arrow::uint64(), false),
        arrow::field("value", arrow::uint64(), false),
    });
    static const auto events = arrow::schema({
        counters->field(0),
        counters->field(1),
        arrow::field("payload", arrow::binary(), false),
    });
    return shape.max_payload == 0 ? counters : events;
}

std::uint8_t *WritableAddress(std::span<std::uint8_t> bytes, const void *data, std::size_t size)
{
    const auto mapping = reinterpret_cast<std::uintptr_t>(bytes.data());
    const auto address = reinterpret_cast<std::uintptr_t>(data);
    if (address < mapping || address - mapping > bytes.size() || size > bytes.size() - (address - mapping)) {
        throw std::runtime_error("Arrow value buffer is outside the writable shared image");
    }
    return bytes.data() + (address - mapping);
}

class ArrowView final : public View {
public:
    ArrowView(std::span<std::uint8_t> bytes, Shape shape)
    {
        auto buffer = std::make_shared<arrow::Buffer>(bytes.data(), bytes.size());
        auto input = std::make_shared<arrow::io::BufferReader>(buffer);
        auto reader = Unwrap(arrow::ipc::RecordBatchFileReader::Open(input));
        if (reader->num_record_batches() != 1 || !reader->schema()->Equals(*Schema(shape))) {
            throw std::runtime_error("Unexpected Arrow IPC schema or batch count");
        }
        batch_ = Unwrap(reader->ReadRecordBatch(0));
        Check(batch_->ValidateFull());
        if (batch_->num_rows() != shape.rows) {
            throw std::runtime_error("Unexpected Arrow IPC row count");
        }
        for (const auto &column : batch_->columns()) {
            if (column->null_count() != 0) {
                throw std::runtime_error("Unexpected null in Arrow IPC image");
            }
        }
        ids_ = static_cast<const arrow::UInt64Array &>(*batch_->column(0)).raw_values();
        values_ = static_cast<const arrow::UInt64Array &>(*batch_->column(1)).raw_values();
        const auto values_size = shape.rows * sizeof(std::uint64_t);
        WritableAddress(bytes, ids_, values_size);
        writable_values_ = WritableAddress(bytes, values_, values_size);
        if (shape.max_payload != 0) {
            payloads_ = &static_cast<const arrow::BinaryArray &>(*batch_->column(2));
            const auto &data = payloads_->value_data();
            writable_payload_ = WritableAddress(bytes, data->data(), data->size());
            const auto &offsets = payloads_->value_offsets();
            WritableAddress(bytes, offsets->data(), offsets->size());
        }
    }

    Record Read(std::uint32_t row) const override
    {
        if (payloads_ == nullptr) {
            return { ids_[row], values_[row], {} };
        }
        const auto payload = payloads_->GetView(row);
        return { ids_[row], values_[row], { payload.data(), payload.size() } };
    }

    std::uint64_t Scan() const override
    {
        return std::accumulate(values_, values_ + batch_->num_rows(), std::uint64_t{ 0 });
    }

    void Update(std::uint32_t row, std::uint64_t value, std::uint8_t first_byte) override
    {
        // The caller owns these IPC bytes and excludes readers during the edit.
        // Only fixed-width values and existing payload bytes belong to this protocol.
        std::memcpy(writable_values_ + row * sizeof(value), &value, sizeof(value));
        if (payloads_ != nullptr && payloads_->value_length(row) != 0) {
            writable_payload_[payloads_->value_offset(row)] = first_byte;
        }
    }

private:
    std::shared_ptr<arrow::RecordBatch> batch_;
    const std::uint64_t *ids_ = nullptr;
    const std::uint64_t *values_ = nullptr;
    const arrow::BinaryArray *payloads_ = nullptr;
    std::uint8_t *writable_values_ = nullptr;
    std::uint8_t *writable_payload_ = nullptr;
};

}  // namespace

std::size_t BuildArrow(std::span<std::uint8_t> bytes, Shape shape)
{
    return BuildPreparedArrow(bytes, shape, {});
}

std::size_t BuildPreparedArrow(std::span<std::uint8_t> bytes, Shape shape, std::span<const Record> records,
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

    arrow::ProxyMemoryPool accounting(arrow::default_memory_pool());
    auto *pool = temporary_peak ? &accounting : arrow::default_memory_pool();
    arrow::UInt64Builder ids(pool);
    arrow::UInt64Builder values(pool);
    arrow::BinaryBuilder payloads(pool);
    Check(ids.Reserve(shape.rows));
    Check(values.Reserve(shape.rows));
    if (shape.max_payload != 0) {
        Check(payloads.Reserve(shape.rows));
    }
    std::vector<std::uint8_t> payload(records.empty() ? shape.max_payload : 0);
    for (std::uint32_t row = 0; row < shape.rows; ++row) {
        Check(ids.Append((records.empty() ? IdAt(row) : records[row].id)));
        Check(values.Append((records.empty() ? ValueAt(row) : records[row].value)));
        if (shape.max_payload != 0) {
            const auto length = PayloadLength(shape, row);
            if (records.empty()) {
                for (std::uint32_t i = 0; i < length; ++i) {
                    payload[i] = PayloadByte(row, i);
                }
            }
            Check(payloads.Append(
                records.empty() ? payload.data() : reinterpret_cast<const std::uint8_t *>(records[row].payload.data()),
                length));
        }
    }
    auto schema = Schema(shape);
    std::vector<std::shared_ptr<arrow::Array>> columns{ Unwrap(ids.Finish()), Unwrap(values.Finish()) };
    if (shape.max_payload != 0) {
        columns.push_back(Unwrap(payloads.Finish()));
    }
    auto batch = arrow::RecordBatch::Make(schema, shape.rows, std::move(columns));
    auto output = Unwrap(arrow::io::BufferOutputStream::Create(4096, pool));
    auto options = arrow::ipc::IpcWriteOptions::Defaults();
    options.memory_pool = pool;
    auto writer = Unwrap(arrow::ipc::MakeFileWriter(output, schema, options));
    Check(writer->WriteRecordBatch(*batch));
    Check(writer->Close());
    auto image = Unwrap(output->Finish());
    const auto size = static_cast<std::size_t>(image->size());
    if (size > bytes.size()) {
        throw std::runtime_error("Arrow IPC image exceeds shared region capacity");
    }
    std::memcpy(bytes.data(), image->data(), size);
    if (temporary_peak)
        *temporary_peak = static_cast<std::size_t>(accounting.max_memory());
    return size;
}

std::unique_ptr<View> OpenArrow(std::span<std::uint8_t> bytes, Shape shape)
{
    return std::make_unique<ArrowView>(bytes, shape);
}

}  // namespace rpcbench::shared_layout

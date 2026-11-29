#include "layout.h"

#include <algorithm>
#include <array>
#include <cerrno>
#include <charconv>
#include <chrono>
#include <iostream>
#include <limits>
#include <new>
#include <optional>
#include <stdexcept>
#include <string>
#include <vector>

#include <fcntl.h>
#include <sys/mman.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

namespace rpcbench::shared_layout {
namespace {

using Clock = std::chrono::steady_clock;
using Bytes = std::span<std::uint8_t>;

constexpr std::array<std::string_view, 4> kNames{ "boost-rows", "boost-columns", "arrow", "flatbuffers" };
constexpr std::array<Build, 4> kBuild{ BuildBoostRows, BuildBoostColumns, BuildArrow, BuildFlatbuffers };
constexpr std::array<Open, 4> kOpen{ OpenBoostRows, OpenBoostColumns, OpenArrow, OpenFlatbuffers };
constexpr std::uint64_t kControlMagic = 0x5250434c41594f55;
constexpr std::uint32_t kScanRepeats = 64;
constexpr std::uint32_t kReopenRepeats = 256;

void Require(bool valid, const char *message)
{
    if (!valid)
        throw std::runtime_error(message);
}

bool ValidSize(Shape shape, std::uint32_t operations)
{
    return shape.rows > 0 && shape.rows <= 131072 && shape.max_payload <= 1024 && operations > 0
           && operations <= 1'000'000;
}

std::uint64_t Elapsed(Clock::time_point start)
{
    return std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now() - start).count();
}

std::uint64_t CpuNow()
{
    timespec value{};
    Require(clock_gettime(CLOCK_PROCESS_CPUTIME_ID, &value) == 0, "clock_gettime failed");
    return static_cast<std::uint64_t>(value.tv_sec) * 1'000'000'000 + value.tv_nsec;
}

struct Timing {
    std::uint64_t wall_ns{}, cpu_ns{}, p50_ns{}, p99_ns{}, p999_ns{};
    std::uint64_t minor_faults{};
    std::uint64_t batch_wall_ns{}, batch_cpu_ns{};
};

struct alignas(64) Control {
    std::uint64_t magic{ kControlMagic };
    Shape shape{};
    std::uint32_t engine{};
    std::uint32_t operations{};
    std::uint64_t image_bytes{}, logical_bytes{}, producer_address{}, consumer_address{};
    std::uint64_t verify_open_ns{}, reopen_ns{}, scan_ns{}, materialize_ns{}, growth_ns{};
    Timing clock, initial_lookup, lookup, update;
    Growth growth;
};

class SharedFd {
public:
    explicit SharedFd(int fd) : fd_(fd)
    {
        Require(fd_ >= 0, "shared image descriptor unavailable");
    }
    ~SharedFd()
    {
        close(fd_);
    }
    SharedFd(const SharedFd &) = delete;
    SharedFd &operator=(const SharedFd &) = delete;

    int Get() const
    {
        return fd_;
    }

private:
    int fd_;
};

class SharedMapping {
public:
    explicit SharedMapping(int fd)
    {
        struct stat status{};
        Require(fstat(fd, &status) == 0 && status.st_size >= static_cast<off_t>(sizeof(Control)),
                "missing shared control header");
        const auto size = static_cast<std::size_t>(status.st_size);
        auto *data = mmap(nullptr, size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
        Require(data != MAP_FAILED, "shared image mmap failed");
        bytes_ = { static_cast<std::uint8_t *>(data), size };
    }
    ~SharedMapping()
    {
        munmap(bytes_.data(), bytes_.size());
    }
    SharedMapping(const SharedMapping &) = delete;
    SharedMapping &operator=(const SharedMapping &) = delete;

    Control &Header() const
    {
        return *reinterpret_cast<Control *>(bytes_.data());
    }

    Bytes Image() const
    {
        return bytes_.subspan(sizeof(Control));
    }

private:
    Bytes bytes_;
};

std::uint64_t MixRecord(Record record)
{
    return record.id + record.value + record.payload.size()
           + (record.payload.empty() ? 0
                                     : static_cast<unsigned char>(record.payload.front())
                                           + static_cast<unsigned char>(record.payload.back()));
}

std::vector<std::uint32_t> Indices(std::uint32_t size, std::uint32_t rows)
{
    std::uint64_t seed = 0x5eeedab17ULL;
    std::vector<std::uint32_t> result(size);
    for (auto &index : result) {
        seed ^= seed << 13;
        seed ^= seed >> 7;
        seed ^= seed << 17;
        index = seed % rows;
    }
    return result;
}

template <class Operation>
Timing Measure(std::size_t iterations, Operation operation)
{
    std::vector<std::uint64_t> samples(iterations);
    rusage before{}, after{};
    Require(getrusage(RUSAGE_SELF, &before) == 0, "getrusage failed");
    const auto cpu = CpuNow();
    const auto wall = Clock::now();
    for (std::size_t index = 0; index < iterations; ++index) {
        const auto start = Clock::now();
        operation(index);
        samples[index] = Elapsed(start);
    }
    const auto wall_ns = Elapsed(wall);
    const auto cpu_ns = CpuNow() - cpu;
    Require(getrusage(RUSAGE_SELF, &after) == 0, "getrusage failed");
    std::sort(samples.begin(), samples.end());
    const auto rank = [&samples](std::size_t thousandths) {
        return samples[(samples.size() * thousandths + 999) / 1000 - 1];
    };
    return { wall_ns,   cpu_ns,    rank(500),
             rank(990), rank(999), static_cast<std::uint64_t>(after.ru_minflt - before.ru_minflt) };
}

template <class Operation>
void MeasureBatch(Timing &timing, std::size_t iterations, Operation operation)
{
    const auto cpu = CpuNow();
    const auto wall = Clock::now();
    for (std::size_t index = 0; index < iterations; ++index)
        operation(index);
    timing.batch_wall_ns = Elapsed(wall);
    timing.batch_cpu_ns = CpuNow() - cpu;
}

std::uint64_t UpdatedValue(std::size_t index)
{
    return (1ULL << 63) | (index + 1);
}
std::uint8_t UpdatedByte(std::size_t index)
{
    return static_cast<std::uint8_t>('A' + index % 26);
}

void CheckPayload(Record record, Shape shape, std::uint32_t row, std::uint8_t first_byte, bool grew)
{
    const auto base = PayloadLength(shape, row);
    Require(record.payload.size() == base + (grew ? kGrowthBytes : 0), "wrong payload length");
    for (std::uint32_t i = 0; i < base; ++i) {
        Require(static_cast<std::uint8_t>(record.payload[i]) == (i == 0 ? first_byte : PayloadByte(row, i)),
                "wrong payload bytes");
    }
    if (grew) {
        Require(std::all_of(record.payload.begin() + base, record.payload.end(),
                            [](char byte) { return byte == kGrowthByte; }),
                "wrong appended data");
    }
}

struct OwnedRecord {
    std::uint64_t id, value;
    std::string payload;
};

void RunConsumer(Control &control, Bytes image)
{
    const auto shape = control.shape;
    auto start = Clock::now();
    auto view = kOpen.at(control.engine)(image, shape);
    control.verify_open_ns = Elapsed(start);
    const auto indices = Indices(control.operations, shape.rows);

    control.clock = Measure(indices.size(), [](std::size_t) {});
    std::uint64_t expected = 0;
    for (const auto row : indices) {
        const auto length = PayloadLength(shape, row);
        expected += IdAt(row) + ValueAt(row) + length;
        if (length)
            expected += PayloadByte(row, 0) + PayloadByte(row, length - 1);
    }
    const auto lookup = [&] {
        std::uint64_t observed = 0;
        auto timing = Measure(indices.size(), [&](std::size_t i) { observed += MixRecord(view->Read(indices[i])); });
        Require(observed == expected, "lookup checksum mismatch");
        return timing;
    };
    control.initial_lookup = lookup();
    for (std::uint32_t row = 0; row < shape.rows; ++row) {
        const auto record = view->Read(row);
        Require(record.id == IdAt(row) && record.value == ValueAt(row), "wrong initial record");
        CheckPayload(record, shape, row, PayloadByte(row, 0), false);
    }
    control.lookup = lookup();
    std::uint64_t batch_observed = 0;
    MeasureBatch(control.lookup, indices.size(),
                 [&](std::size_t i) { batch_observed += MixRecord(view->Read(indices[i])); });
    Require(batch_observed == expected, "batch lookup checksum mismatch");

    std::uint64_t reopened = 0;
    start = Clock::now();
    for (std::uint32_t i = 0; i < kReopenRepeats; ++i) {
        reopened += kOpen.at(control.engine)(image, shape)->Read(0).value;
    }
    control.reopen_ns = Elapsed(start);
    Require(reopened == kReopenRepeats * ValueAt(0), "reopened view checksum mismatch");

    std::uint64_t observed = 0;
    start = Clock::now();
    for (std::uint32_t i = 0; i < kScanRepeats; ++i)
        observed += view->Scan();
    control.scan_ns = Elapsed(start);
    Require(observed == kScanRepeats * (3ULL * shape.rows * (shape.rows + 1) / 2), "scan checksum mismatch");

    start = Clock::now();
    std::vector<OwnedRecord> decoded;
    decoded.reserve(shape.rows);
    for (std::uint32_t row = 0; row < shape.rows; ++row) {
        const auto record = view->Read(row);
        decoded.push_back({ record.id, record.value, std::string(record.payload) });
    }
    control.materialize_ns = Elapsed(start);
    for (std::uint32_t row = 0; row < shape.rows; ++row) {
        const auto &record = decoded[row];
        Require(record.id == IdAt(row) && record.value == ValueAt(row), "wrong decoded record");
        CheckPayload({ record.id, record.value, record.payload }, shape, row, PayloadByte(row, 0), false);
    }

    const auto update = [&](std::size_t i) { view->Update(indices[i], UpdatedValue(i), UpdatedByte(i)); };
    control.update = Measure(indices.size(), update);
    MeasureBatch(control.update, indices.size(), update);
    if (shape.max_payload != 0) {
        start = Clock::now();
        control.growth = view->Grow(shape.rows / 2);
        control.growth_ns = Elapsed(start);
    }
}

void Consume(int inherited_fd)
{
    const SharedFd fd(inherited_fd);
    Require(fcntl(fd.Get(), F_GET_SEALS) >= 0, "expected an anonymous shared image");
    SharedMapping first(fd.Get());
    std::optional<SharedMapping> alternate;
    auto *region = &first;
    if (reinterpret_cast<std::uintptr_t>(&first.Header()) == first.Header().producer_address) {
        alternate.emplace(fd.Get());
        region = &*alternate;
    }
    auto &control = region->Header();
    auto image = region->Image();
    Require(control.magic == kControlMagic && control.engine < kOpen.size()
                && ValidSize(control.shape, control.operations) && control.image_bytes <= image.size(),
            "invalid shared control header");
    control.consumer_address = reinterpret_cast<std::uintptr_t>(&control);
    Require(control.consumer_address != control.producer_address, "same virtual address in both processes");
    RunConsumer(control, image.first(control.image_bytes));
}

void CheckPeerWrites(const Control &control, Bytes image)
{
    const auto shape = control.shape;
    auto view = kOpen.at(control.engine)(image, shape);
    const auto indices = Indices(control.operations, shape.rows);
    std::vector<std::uint64_t> expected_values(shape.rows);
    std::vector<std::uint8_t> expected_first_bytes(shape.rows);
    for (std::uint32_t row = 0; row < shape.rows; ++row) {
        expected_values[row] = ValueAt(row);
        expected_first_bytes[row] = PayloadByte(row, 0);
    }
    for (std::size_t i = 0; i < indices.size(); ++i) {
        expected_values[indices[i]] = UpdatedValue(i);
        expected_first_bytes[indices[i]] = UpdatedByte(i);
    }
    for (std::uint32_t row = 0; row < shape.rows; ++row) {
        const auto record = view->Read(row);
        Require(record.id == IdAt(row) && record.value == expected_values[row], "peer did not observe new value");
        CheckPayload(record, shape, row, expected_first_bytes[row], control.growth.supported && row == shape.rows / 2);
    }
}

void PrintTiming(const char *label, Timing timing)
{
    std::cout << ",\"" << label << "\":{\"wall_ns\":" << timing.wall_ns << ",\"cpu_ns\":" << timing.cpu_ns
              << ",\"p50_ns\":" << timing.p50_ns << ",\"p99_ns\":" << timing.p99_ns << ",\"p999_ns\":" << timing.p999_ns
              << ",\"minor_faults\":" << timing.minor_faults << ",\"batch_wall_ns\":" << timing.batch_wall_ns
              << ",\"batch_cpu_ns\":" << timing.batch_cpu_ns << '}';
}

void Produce(std::uint32_t engine, Shape shape, std::uint32_t operations)
{
    const SharedFd fd(memfd_create("rpcbench_layout", MFD_CLOEXEC));
    const std::size_t capacity = 4096 + static_cast<std::size_t>(shape.rows) * (128 + shape.max_payload);
    Require(ftruncate(fd.Get(), sizeof(Control) + capacity) == 0, "shared image truncate failed");
    SharedMapping region(fd.Get());
    auto &control = *new (&region.Header()) Control{};
    control.shape = shape;
    control.engine = engine;
    control.operations = operations;
    control.producer_address = reinterpret_cast<std::uintptr_t>(&control);

    const auto start = Clock::now();
    auto image = region.Image();
    control.image_bytes = kBuild.at(engine)(image, shape);
    const auto build_ns = Elapsed(start);
    Require(control.image_bytes > 0 && control.image_bytes <= image.size(), "invalid image extent");
    control.logical_bytes = 16ULL * shape.rows;
    for (std::uint32_t row = 0; row < shape.rows; ++row)
        control.logical_bytes += PayloadLength(shape, row);

    const auto worker_fd = std::to_string(fd.Get());
    const auto child = fork();
    Require(child >= 0, "fork failed");
    if (child == 0) {
        // Only the worker inherits the anonymous image across exec.
        if (fcntl(fd.Get(), F_SETFD, 0) == 0) {
            execl("/proc/self/exe", "rpc_shared_layout", "--worker", worker_fd.c_str(), static_cast<char *>(nullptr));
        }
        _exit(127);
    }
    int status = 0;
    pid_t waited;
    do {
        waited = waitpid(child, &status, 0);
    } while (waited < 0 && errno == EINTR);
    Require(waited == child && WIFEXITED(status) && WEXITSTATUS(status) == 0, "shared-memory worker failed");
    Require(control.consumer_address != 0 && control.consumer_address != control.producer_address,
            "missing independent mapping evidence");
    const bool expected_growth = engine < 2 && shape.max_payload != 0;
    Require(control.growth.supported == expected_growth, "unexpected length-change capability");
    CheckPeerWrites(control, image.first(control.image_bytes));

    std::cout << "{\"layout\":\"" << kNames[engine] << "\",\"rows\":" << shape.rows
              << ",\"max_payload\":" << shape.max_payload << ",\"operations\":" << operations
              << ",\"logical_bytes\":" << control.logical_bytes << ",\"image_bytes\":" << control.image_bytes
              << ",\"mapped_capacity_bytes\":" << capacity << ",\"build_ns\":" << build_ns
              << ",\"checked_open_ns\":" << control.verify_open_ns << ",\"reopen_ns\":" << control.reopen_ns
              << ",\"reopen_repeats\":" << kReopenRepeats << ",\"materialize_ns\":" << control.materialize_ns
              << ",\"scan_ns\":" << control.scan_ns << ",\"scan_repeats\":" << kScanRepeats
              << ",\"verified_rows\":" << shape.rows << ",\"independent_mapping\":true";
    PrintTiming("clock", control.clock);
    PrintTiming("initial_lookup", control.initial_lookup);
    PrintTiming("lookup", control.lookup);
    PrintTiming("update", control.update);
    std::cout << ",\"growth\":";
    if (control.growth.supported) {
        std::cout << "{\"added_bytes\":" << kGrowthBytes << ",\"wall_ns\":" << control.growth_ns
                  << ",\"moved_bytes\":" << control.growth.moved_bytes
                  << ",\"rewritten_offsets\":" << control.growth.rewritten_offsets << '}';
    } else {
        std::cout << "null";
    }
    std::cout << "}\n";
}

std::uint32_t Parse(std::string_view text)
{
    std::uint32_t value = 0;
    const auto end = text.data() + text.size();
    const auto result = std::from_chars(text.data(), end, value);
    Require(result.ec == std::errc{} && result.ptr == end, "expected an unsigned decimal argument");
    return value;
}

void Run(int argc, char **argv)
{
    if (argc == 3 && std::string_view(argv[1]) == "--worker") {
        const auto fd = Parse(argv[2]);
        Require(fd <= static_cast<std::uint32_t>(std::numeric_limits<int>::max()), "invalid shared image descriptor");
        Consume(static_cast<int>(fd));
        return;
    }
    Require(argc == 5, "usage: rpc_shared_layout LAYOUT ROWS MAX_PAYLOAD OPERATIONS");
    const auto selected = std::find(kNames.begin(), kNames.end(), argv[1]);
    Require(selected != kNames.end(), "expected boost-rows, boost-columns, arrow or flatbuffers");
    const Shape shape{ Parse(argv[2]), Parse(argv[3]) };
    const auto operations = Parse(argv[4]);
    Require(ValidSize(shape, operations), "invalid benchmark size");
    Produce(selected - kNames.begin(), shape, operations);
}

}  // namespace
}  // namespace rpcbench::shared_layout

int main(int argc, char **argv)
{
    try {
        rpcbench::shared_layout::Run(argc, argv);
        return 0;
    } catch (const std::exception &error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}

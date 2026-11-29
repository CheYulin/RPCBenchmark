#include "layout.h"

#include <algorithm>
#include <array>
#include <cerrno>
#include <charconv>
#include <chrono>
#include <cstring>
#include <ctime>
#include <iostream>
#include <new>
#include <stdexcept>
#include <vector>

#include <sched.h>
#include <sys/mman.h>
#include <sys/resource.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <unistd.h>

namespace rpcbench::shared_layout {
namespace {
using Time = std::chrono::steady_clock;
using Number = std::uint64_t;
constexpr std::size_t kLimit = 1024;
constexpr unsigned kWarmup = 256;
constexpr unsigned kRows = 6;
constexpr unsigned kFinalRows = 8;
constexpr unsigned kKeys = 16;
constexpr unsigned kChurn = 32;
constexpr unsigned kSlots = 32;
constexpr std::uint8_t kEmpty = 0;
constexpr unsigned kPayload = 16;

enum Phase {
    Encode,
    OpenImage,
    Decode,
    Traverse,
    Lookup,
    Update,
    Append,
    Expand,
    InsertErase,
    FinalTraverse,
    ReadComplete,
    Publish,
    RequestHandoff,
    WorkerWall,
    ResponseHandoff,
    EndToEnd,
    ReadbackVerify,
    PhaseCount
};
constexpr std::array<std::string_view, PhaseCount> kPhases{
    "encode",          "open",          "decode_owned",     "traverse",       "lookup32",       "update",
    "append_reserved", "expand_append", "insert_erase_32",  "final_traverse", "read_complete",  "publish",
    "request_handoff", "worker_wall",   "response_handoff", "end_to_end",     "readback_verify"
};
enum class Mode { Combined, Direct, Owned };

void Check(bool condition, const char *message)
{
    if (!condition)
        throw std::runtime_error(message);
}

Number Ns(Time::time_point start)
{
    return std::chrono::duration_cast<std::chrono::nanoseconds>(Time::now() - start).count();
}

// Make the produced object observable before taking the end timestamp.
template <class T>
void Observe(const T &value)
{
    asm volatile("" : : "g"(&value) : "memory");
}

Number Stamp()
{
    return std::chrono::duration_cast<std::chrono::nanoseconds>(Time::now().time_since_epoch()).count();
}

Number Cpu()
{
    timespec ts{};
    Check(clock_gettime(CLOCK_PROCESS_CPUTIME_ID, &ts) == 0, "CPU clock");
    return ts.tv_sec * 1'000'000'000ULL + ts.tv_nsec;
}

Number Rss()
{
    rusage r{};
    Check(getrusage(RUSAGE_SELF, &r) == 0, "RSS counters");
    return r.ru_maxrss;
}

void Pin(unsigned cpu)
{
    Check(cpu < CPU_SETSIZE, "CPU index exceeds affinity mask");
    cpu_set_t set;
    CPU_ZERO(&set);
    CPU_SET(cpu, &set);
    Check(sched_setaffinity(0, sizeof(set), &set) == 0, "CPU affinity failed");
}

struct Descriptor {
    int fd;
    ~Descriptor()
    {
        if (fd >= 0)
            close(fd);
    }
};

struct SharedImages {
    alignas(64) std::array<std::uint8_t, kLimit> bytes[2];
};

struct Mapping {
    SharedImages *images;
    explicit Mapping(int fd)
    {
        auto *mapped = mmap(nullptr, sizeof(SharedImages), PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
        Check(mapped != MAP_FAILED, "mmap failed");
        images = static_cast<SharedImages *>(mapped);
    }
    ~Mapping()
    {
        munmap(images, sizeof(SharedImages));
    }
    Mapping(const Mapping &) = delete;
    Mapping &operator=(const Mapping &) = delete;
};

template <class T>
void Send(int fd, const T &packet)
{
    Check(send(fd, &packet, sizeof(packet), MSG_NOSIGNAL) == static_cast<ssize_t>(sizeof(packet)), "send handshake");
}

template <class T>
T Receive(int fd)
{
    T packet{};
    Check(recv(fd, &packet, sizeof(packet), MSG_WAITALL) == static_cast<ssize_t>(sizeof(packet)), "receive handshake");
    return packet;
}

struct Result {
    Number arrived{}, completed{};
    std::array<Number, PhaseCount> durations{};
    std::size_t bytes{}, shared_peak{}, rebuild_temporary_peak{};
    Number read_sum{}, lookup_sum{}, update_sum{}, final_sum{};
    unsigned image{};
};

void CompleteRead(Result &result, std::size_t bytes, Time::time_point start)
{
    result.durations[ReadComplete] = Ns(start);
    result.bytes = result.shared_peak = bytes;
}

struct Entry {
    Number id{}, value{};
};

struct Row {
    Number id{}, value{};
    std::uint16_t length{}, next{};
    std::array<char, kPayload> payload{};

    Record Read() const
    {
        return { id, value, { payload.data(), length } };
    }
};

Number Sum(Record row)
{
    Number sum = row.id + row.value;
    for (unsigned char byte : row.payload)
        sum += byte;
    return sum;
}

struct SequenceInput {
    std::array<Row, kFinalRows> rows{};
    std::array<Record, kFinalRows> views{};

    SequenceInput()
    {
        for (unsigned i = 0; i < rows.size(); ++i) {
            auto &row = rows[i];
            row.id = IdAt(i);
            row.value = ValueAt(i);
            row.length = PayloadLength({ kFinalRows, kPayload }, i);
            for (unsigned j = 0; j < row.length; ++j)
                row.payload[j] = static_cast<char>(PayloadByte(i, j));
        }
        Refresh();
    }

    void Refresh()
    {
        for (unsigned i = 0; i < rows.size(); ++i)
            views[i] = rows[i].Read();
    }
};

Row Own(Record row)
{
    Row owned{ row.id, row.value, static_cast<std::uint16_t>(row.payload.size()), 0, {} };
    Check(row.payload.size() <= owned.payload.size(), "payload exceeds native row width");
    std::copy(row.payload.begin(), row.payload.end(), owned.payload.begin());
    return owned;
}

Number ExpectedSequence()
{
    SequenceInput input;
    Number sum = 0;
    for (unsigned i = 0; i < kRows; ++i)
        sum += Sum(input.views[i]);
    return sum;
}

void VerifyRows(const std::array<Row, kFinalRows> &rows)
{
    SequenceInput expected;
    for (unsigned i = 0; i < rows.size(); ++i) {
        const auto want = expected.views[i];
        const auto got = rows[i].Read();
        Check(got.id == want.id && got.value == want.value + (i < kRows ? 1 : 0) && got.payload == want.payload,
              "cross-process sequence readback");
    }
}

struct SequenceHeader {
    std::uint16_t count{}, capacity{};
};

using Area = std::array<std::uint8_t, kLimit>;
struct SequenceView {
    SequenceHeader &header;
    std::span<Row> rows;
};

SequenceView SequenceAt(Area &area, unsigned capacity)
{
    constexpr std::size_t offset = alignof(Row);
    Check(capacity <= (area.size() - offset) / sizeof(Row), "sequence image exceeds 1 KiB");
    return { *reinterpret_cast<SequenceHeader *>(area.data()),
             { reinterpret_cast<Row *>(area.data() + offset), capacity } };
}

SequenceView NewSequence(Area &area, unsigned capacity)
{
    auto view = SequenceAt(area, capacity);
    new (&view.header) SequenceHeader{ 0, static_cast<std::uint16_t>(capacity) };
    return view;
}

std::size_t Extent(SequenceView view)
{
    return alignof(Row) + view.rows.size_bytes();
}

template <bool Linked>
void AppendRow(SequenceView view, Row row)
{
    const auto index = view.header.count;
    Check(index < view.rows.size(), "sequence capacity");
    new (&view.rows[index]) Row(row);
    if constexpr (Linked) {
        if (index != 0)
            view.rows[index - 1].next = index;
    }
    ++view.header.count;
}

template <bool Linked>
std::array<Row, kFinalRows> ReadSequence(SequenceView view)
{
    std::array<Row, kFinalRows> result{};
    Check(view.header.count <= result.size(), "too many sequence rows");
    unsigned index = 0;
    for (unsigned i = 0; i < view.header.count; ++i) {
        Check(index < view.header.count, "sequence link out of bounds");
        result[i] = view.rows[index];
        index = Linked ? view.rows[index].next : index + 1;
    }
    return result;
}

template <bool Linked>
Number ProcessSequence(SequenceView view)
{
    unsigned index = 0;
    Number sum = 0;
    for (unsigned i = 0; i < view.header.count; ++i) {
        sum += Sum(view.rows[index].Read());
        index = Linked ? view.rows[index].next : index + 1;
    }
    return sum;
}

template <bool Linked>
struct SequenceWorkload {
    SequenceInput input;

    std::size_t Write(SharedImages &images, std::size_t &temporary_peak)
    {
        temporary_peak = 0;
        auto view = NewSequence(images.bytes[0], kRows + 1);
        for (unsigned i = 0; i < kRows; ++i)
            AppendRow<Linked>(view, input.rows[i]);
        return Extent(view);
    }

    Result Work(SharedImages &images, std::size_t bytes, Mode mode)
    {
        Result r;
        const auto read_start = Time::now();
        auto start = read_start;
        auto view = SequenceAt(images.bytes[0], kRows + 1);
        Check(view.header.count == kRows && view.header.capacity == view.rows.size() && bytes == Extent(view),
              "sequence metadata mismatch");
        r.durations[OpenImage] = Ns(start);
        if (mode == Mode::Direct) {
            start = Time::now();
            r.read_sum = ProcessSequence<Linked>(view);
            Observe(r.read_sum);
            r.durations[Traverse] = Ns(start);
            CompleteRead(r, bytes, read_start);
            return r;
        }
        start = Time::now();
        const auto decoded = ReadSequence<Linked>(view);
        Observe(decoded);
        r.durations[Decode] = Ns(start);
        start = Time::now();
        if (mode == Mode::Owned) {
            for (unsigned i = 0; i < kRows; ++i)
                r.read_sum += Sum(decoded[i].Read());
        } else {
            r.read_sum = ProcessSequence<Linked>(view);
        }
        Observe(r.read_sum);
        r.durations[Traverse] = Ns(start);
        if (mode == Mode::Owned) {
            CompleteRead(r, bytes, read_start);
            return r;
        }
        Number decoded_sum = 0;
        for (unsigned i = 0; i < kRows; ++i)
            decoded_sum += Sum(decoded[i].Read());
        Check(decoded_sum == r.read_sum, "sequence materialization mismatch");
        start = Time::now();
        for (unsigned i = 0; i < kRows; ++i)
            ++view.rows[i].value;
        r.durations[Update] = Ns(start);
        start = Time::now();
        AppendRow<Linked>(view, input.rows[kRows]);
        r.durations[Append] = Ns(start);
        start = Time::now();
        auto grown = NewSequence(images.bytes[1], 2 * view.header.capacity);
        for (unsigned i = 0; i < view.header.count; ++i)
            AppendRow<Linked>(grown, view.rows[i]);
        AppendRow<Linked>(grown, input.rows[kRows + 1]);
        r.durations[Expand] = Ns(start);
        r.bytes = Extent(grown);
        r.shared_peak = bytes + r.bytes;
        r.image = 1;
        return r;
    }

    void Verify(SharedImages &images, const Result &r, Mode mode)
    {
        if (mode != Mode::Combined) {
            Check(r.read_sum == ExpectedSequence(), "sequence read checksum");
            return;
        }
        auto view = SequenceAt(images.bytes[r.image], 2 * (kRows + 1));
        Check(view.header.count == kFinalRows && r.read_sum == ExpectedSequence(), "sequence result mismatch");
        VerifyRows(ReadSequence<Linked>(view));
    }
};

struct FormatWorkload {
    PreparedBuild build;
    Open open;
    SequenceInput input;

    std::size_t Write(SharedImages &images, std::size_t &temporary_peak)
    {
        return build(images.bytes[0], { kRows, kPayload }, std::span(input.views).first(kRows), &temporary_peak);
    }

    Result Work(SharedImages &images, std::size_t bytes, Mode mode)
    {
        Result r;
        const auto read_start = Time::now();
        auto start = read_start;
        auto view = open(std::span(images.bytes[0]).first(bytes), { kRows, kPayload });
        r.durations[OpenImage] = Ns(start);
        if (mode == Mode::Direct) {
            start = Time::now();
            for (unsigned i = 0; i < kRows; ++i)
                r.read_sum += Sum(view->Read(i));
            Observe(r.read_sum);
            r.durations[Traverse] = Ns(start);
            CompleteRead(r, bytes, read_start);
            return r;
        }
        start = Time::now();
        std::array<Row, kFinalRows> decoded{};
        for (unsigned i = 0; i < kRows; ++i)
            decoded[i] = Own(view->Read(i));
        Observe(decoded);
        r.durations[Decode] = Ns(start);
        start = Time::now();
        for (unsigned i = 0; i < kRows; ++i)
            r.read_sum += Sum(mode == Mode::Owned ? decoded[i].Read() : view->Read(i));
        Observe(r.read_sum);
        r.durations[Traverse] = Ns(start);
        if (mode == Mode::Owned) {
            CompleteRead(r, bytes, read_start);
            return r;
        }
        Number decoded_sum = 0;
        for (unsigned i = 0; i < kRows; ++i)
            decoded_sum += Sum(decoded[i].Read());
        Check(decoded_sum == r.read_sum, "format materialization mismatch");
        start = Time::now();
        for (unsigned i = 0; i < kRows; ++i) {
            ++decoded[i].value;
            view->Update(i, decoded[i].value, static_cast<std::uint8_t>(decoded[i].payload[0]));
        }
        r.durations[Update] = Ns(start);
        start = Time::now();
        for (unsigned i = kRows; i < kFinalRows; ++i)
            decoded[i] = input.rows[i];
        std::array<Record, kFinalRows> records{};
        for (unsigned i = 0; i < kFinalRows; ++i)
            records[i] = decoded[i].Read();
        r.bytes = build(images.bytes[1], { kFinalRows, kPayload }, records, &r.rebuild_temporary_peak);
        r.durations[Expand] = Ns(start);
        r.shared_peak = bytes + r.bytes;
        r.image = 1;
        return r;
    }

    void Verify(SharedImages &images, const Result &r, Mode mode)
    {
        if (mode != Mode::Combined) {
            Check(r.read_sum == ExpectedSequence(), "format read checksum");
            return;
        }
        auto view = open(std::span(images.bytes[r.image]).first(r.bytes), { kFinalRows, kPayload });
        std::array<Row, kFinalRows> final{};
        for (unsigned i = 0; i < kFinalRows; ++i)
            final[i] = Own(view->Read(i));
        Check(r.read_sum == ExpectedSequence(), "format scan checksum");
        VerifyRows(final);
    }
};

Number Mix(Number x)
{
    x = (x ^ (x >> 30)) * 0xbf58476d1ce4e5b9ULL;
    x = (x ^ (x >> 27)) * 0x94d049bb133111ebULL;
    return x ^ (x >> 31);
}

enum class MapKind { Sorted, Inline, Indexed };

template <MapKind Kind>
struct Table {
    std::uint16_t count{};
    std::array<Entry, Kind == MapKind::Inline ? kSlots : kKeys + 1> rows{};
    std::array<std::uint8_t, Kind == MapKind::Indexed ? kSlots : 0> index{};

    static unsigned Next(unsigned i)
    {
        return (i + 1) % kSlots;
    }

    Number Key(unsigned slot) const
    {
        if constexpr (Kind == MapKind::Inline)
            return rows[slot].id;
        return index[slot] == kEmpty ? 0 : rows[index[slot] - 1].id;
    }

    unsigned Slot(Number key) const
    {
        auto i = static_cast<unsigned>(Mix(key) % kSlots);
        while (Key(i) != 0 && Key(i) != key)
            i = Next(i);
        return i;
    }

    auto Lower(Number key)
    {
        return std::lower_bound(rows.begin(), rows.begin() + count, key,
                                [](auto entry, Number k) { return entry.id < k; });
    }

    Entry *Find(Number key)
    {
        if constexpr (Kind == MapKind::Sorted) {
            auto it = Lower(key);
            return it != rows.begin() + count && it->id == key ? &*it : nullptr;
        } else {
            const auto slot = Slot(key);
            if (Key(slot) == 0)
                return nullptr;
            if constexpr (Kind == MapKind::Inline)
                return &rows[slot];
            return &rows[index[slot] - 1];
        }
    }

    void Insert(Entry entry)
    {
        Check(count < kKeys + 1 && entry.id != 0, "map insert key or capacity");
        if constexpr (Kind == MapKind::Sorted) {
            auto pos = Lower(entry.id);
            Check(pos == rows.begin() + count || pos->id != entry.id, "duplicate sorted key");
            std::move_backward(pos, rows.begin() + count, rows.begin() + count + 1);
            *pos = entry;
        } else {
            const auto slot = Slot(entry.id);
            Check(Key(slot) == 0, "duplicate hash key");
            if constexpr (Kind == MapKind::Inline) {
                rows[slot] = entry;
            } else {
                index[slot] = count + 1;
                rows[count] = entry;
            }
        }
        ++count;
    }

    void Erase(Number key)
    {
        if constexpr (Kind == MapKind::Sorted) {
            auto pos = Lower(key);
            Check(pos != rows.begin() + count && pos->id == key, "missing sorted erase key");
            std::move(pos + 1, rows.begin() + count, pos);
        } else {
            auto slot = Slot(key);
            Check(Key(slot) == key, "missing hash erase key");
            if constexpr (Kind == MapKind::Inline)
                rows[slot] = {};
            else {
                const auto erased = index[slot];
                if (erased != count) {
                    index[Slot(rows[count - 1].id)] = erased;
                    rows[erased - 1] = rows[count - 1];
                }
                index[slot] = 0;
            }
            for (slot = Next(slot); Key(slot) != 0; slot = Next(slot)) {
                const auto displaced = Key(slot);
                if constexpr (Kind == MapKind::Inline) {
                    const auto entry = rows[slot];
                    rows[slot] = {};
                    rows[Slot(displaced)] = entry;
                } else {
                    const auto row = index[slot];
                    index[slot] = 0;
                    index[Slot(displaced)] = row;
                }
            }
        }
        --count;
    }

    template <class Visit>
    void VisitAll(Visit visit) const
    {
        if constexpr (Kind == MapKind::Inline) {
            for (auto entry : rows)
                if (entry.id != 0)
                    visit(entry);
        } else {
            for (unsigned i = 0; i < count; ++i)
                visit(rows[i]);
        }
    }
};

template <MapKind Kind>
struct MapWorkload {
    std::array<Entry, kKeys> input{};
    std::array<Number, 32> queries{};
    std::array<Entry, kChurn> additions{};
    Number expected_sum{}, expected_matches{};

    MapWorkload()
    {
        for (unsigned i = 0; i < kKeys; ++i) {
            input[i] = { Mix(i + 1), i + 1 };
            expected_sum += input[i].id + input[i].value;
            expected_matches += input[i].value;
            queries[2 * i] = input[i].id;
            queries[2 * i + 1] = Mix(i + 1000);
        }
        for (unsigned i = 0; i < additions.size(); ++i)
            additions[i] = { Mix(i + 2000), i + 100 };
    }

    using Image = Table<Kind>;
    static Image &Read(SharedImages &images)
    {
        return *reinterpret_cast<Image *>(images.bytes[0].data());
    }

    std::size_t Write(SharedImages &images, std::size_t &temporary_peak)
    {
        temporary_peak = 0;
        static_assert(sizeof(Image) <= kLimit);
        auto &map = *new (images.bytes[0].data()) Image{};
        for (auto entry : input)
            map.Insert(entry);
        return sizeof(Image);
    }

    Result Work(SharedImages &images, std::size_t bytes, Mode mode)
    {
        Result r;
        const auto read_start = Time::now();
        auto start = read_start;
        auto &map = Read(images);
        Check(bytes == sizeof(Image) && map.count == kKeys, "map shape");
        r.durations[OpenImage] = Ns(start);
        if (mode == Mode::Direct) {
            start = Time::now();
            map.VisitAll([&](Entry entry) { r.read_sum += entry.id + entry.value; });
            Observe(r.read_sum);
            r.durations[Traverse] = Ns(start);
            CompleteRead(r, bytes, read_start);
            return r;
        }
        start = Time::now();
        std::array<Entry, kKeys> decoded{};
        unsigned used = 0;
        map.VisitAll([&](Entry entry) { decoded[used++] = entry; });
        Observe(decoded);
        r.durations[Decode] = Ns(start);
        start = Time::now();
        if (mode == Mode::Owned) {
            for (auto entry : decoded)
                r.read_sum += entry.id + entry.value;
        } else {
            map.VisitAll([&](Entry entry) { r.read_sum += entry.id + entry.value; });
        }
        Observe(r.read_sum);
        r.durations[Traverse] = Ns(start);
        if (mode == Mode::Owned) {
            CompleteRead(r, bytes, read_start);
            return r;
        }
        Number decoded_sum = 0;
        for (auto row : decoded)
            decoded_sum += row.id + row.value;
        Check(used == kKeys && decoded_sum == r.read_sum, "map materialization mismatch");
        start = Time::now();
        for (auto key : queries) {
            const auto *entry = map.Find(key);
            r.lookup_sum += entry ? entry->value : 0;
        }
        Observe(r.lookup_sum);
        r.durations[Lookup] = Ns(start);
        start = Time::now();
        for (const auto entry : input)
            ++map.Find(entry.id)->value;
        r.durations[Update] = Ns(start);
        for (const auto entry : input)
            r.update_sum += map.Find(entry.id)->value;
        start = Time::now();
        for (unsigned i = 0; i < kChurn; ++i) {
            map.Insert(additions[i]);
            map.Erase(i < kKeys ? input[i].id : additions[i - kKeys].id);
        }
        r.durations[InsertErase] = Ns(start);
        start = Time::now();
        map.VisitAll([&](Entry entry) { r.final_sum += entry.id + entry.value; });
        Observe(r.final_sum);
        r.durations[FinalTraverse] = Ns(start);
        r.bytes = r.shared_peak = bytes;
        return r;
    }

    void Verify(SharedImages &images, const Result &r, Mode mode)
    {
        if (mode != Mode::Combined) {
            Check(r.read_sum == expected_sum, "map read checksum");
            return;
        }
        auto &map = Read(images);
        Check(map.count == kKeys && r.read_sum == expected_sum && r.lookup_sum == expected_matches
                  && r.update_sum == expected_matches + kKeys,
              "map result mismatch");
        Number expected_final = 0;
        for (unsigned i = 0; i < kKeys; ++i) {
            expected_final += additions[i + kKeys].id + additions[i + kKeys].value;
            Check(!map.Find(input[i].id) && !map.Find(additions[i].id), "map erase readback");
            const auto *entry = map.Find(additions[i + kKeys].id);
            Check(entry && entry->value == additions[i + kKeys].value, "map insertion readback");
        }
        Check(r.final_sum == expected_final, "map final traversal checksum");
    }
};

template <class Workload>
void Run(Workload workload, unsigned iterations, unsigned producer_cpu, unsigned worker_cpu, Mode mode)
{
    Pin(producer_cpu);
    const Descriptor mem{ memfd_create("rpcbench_layout_workload", MFD_CLOEXEC) };
    Check(mem.fd >= 0 && ftruncate(mem.fd, sizeof(SharedImages)) == 0, "anonymous image allocation");
    Mapping parent(mem.fd);
    int channels[2];
    Check(socketpair(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC, 0, channels) == 0, "socketpair");
    Descriptor tx{ channels[0] }, rx{ channels[1] };
    const auto pid = fork();
    Check(pid >= 0, "fork");
    if (pid == 0) {
        try {
            close(tx.fd);
            Pin(worker_cpu);
            Mapping worker(mem.fd);
            Check(worker.images != parent.images, "worker mapping address reused");
            Check(munmap(parent.images, sizeof(SharedImages)) == 0, "release inherited mapping");
            Number cpu = 0;
            for (unsigned i = 0; i < iterations + kWarmup; ++i) {
                if (i == kWarmup)
                    cpu = Cpu();
                const auto bytes = Receive<std::size_t>(rx.fd);
                const auto received = Stamp();
                Check(bytes <= kLimit, "input image size");
                auto r = workload.Work(*worker.images, bytes, mode);
                Check(r.bytes <= kLimit && r.shared_peak <= sizeof(SharedImages), "output image budget");
                r.arrived = received;
                r.completed = Stamp();
                Send(rx.fd, r);
            }
            Send(rx.fd, std::array<Number, 2>{ Cpu() - cpu, Rss() });
            _exit(0);
        } catch (const std::exception &e) {
            std::cerr << e.what() << '\n';
            _exit(1);
        }
    }
    close(rx.fd);
    rx.fd = -1;
    std::array<std::vector<Number>, PhaseCount> samples;
    for (auto &s : samples)
        s.reserve(iterations);
    using Paired = std::array<Number, 5>;
    std::vector<Paired> paired;
    paired.reserve(iterations);
    std::size_t max_initial = 0, max_final = 0, peak = 0;
    std::size_t write_temporary_peak = 0, rebuild_temporary_peak = 0, combined_bound = 0;
    Number cpu = 0;
    try {
        for (unsigned i = 0; i < iterations + kWarmup; ++i) {
            if (i == kWarmup)
                cpu = Cpu();
            std::size_t temporary_peak = 0;
            const auto start = Stamp();
            const auto bytes = workload.Write(*parent.images, temporary_peak);
            const auto encode = Stamp() - start;
            Check(bytes <= kLimit, "encoded image budget");
            const auto sent = Stamp();
            Send(tx.fd, bytes);
            auto r = Receive<Result>(tx.fd);
            const auto ack = Stamp();
            Check(start <= sent && sent <= r.arrived && r.arrived <= r.completed && r.completed <= ack,
                  "cross-process monotonic timestamps");
            const Paired item{ ack - start, sent - start, r.arrived - sent, r.completed - r.arrived,
                               ack - r.completed };
            Check(item[0] == item[1] + item[2] + item[3] + item[4], "paired latency boundaries");
            r.durations[EndToEnd] = item[0];
            r.durations[Publish] = item[1];
            r.durations[RequestHandoff] = item[2];
            r.durations[WorkerWall] = item[3];
            r.durations[ResponseHandoff] = item[4];
            r.durations[Encode] = encode;
            const auto verify_start = Time::now();
            workload.Verify(*parent.images, r, mode);
            r.durations[ReadbackVerify] = Ns(verify_start);
            if (i < kWarmup)
                continue;
            max_initial = std::max(max_initial, bytes);
            max_final = std::max(max_final, r.bytes);
            peak = std::max(peak, r.shared_peak);
            write_temporary_peak = std::max(write_temporary_peak, temporary_peak);
            rebuild_temporary_peak = std::max(rebuild_temporary_peak, r.rebuild_temporary_peak);
            combined_bound =
                std::max({ combined_bound, bytes + temporary_peak, r.shared_peak + r.rebuild_temporary_peak });
            paired.push_back(item);
            for (unsigned phase = 0; phase < PhaseCount; ++phase) {
                if (r.durations[phase] != 0)
                    samples[phase].push_back(r.durations[phase]);
            }
        }
    } catch (...) {
        close(tx.fd);
        tx.fd = -1;
        int status = 0;
        while (waitpid(pid, &status, 0) < 0 && errno == EINTR) {
        }
        throw;
    }
    const auto producer_time = Cpu() - cpu;
    const auto resources = Receive<std::array<Number, 2>>(tx.fd);
    int status = 0;
    pid_t exited;
    do {
        exited = waitpid(pid, &status, 0);
    } while (exited < 0 && errno == EINTR);
    Check(exited == pid && WIFEXITED(status) && WEXITSTATUS(status) == 0, "worker did not exit successfully");
    std::cout << "{\"samples\":" << iterations << ",\"initial_bytes\":" << max_initial
              << ",\"final_bytes\":" << max_final << ",\"shared_image_peak_bytes\":" << peak
              << ",\"write_encoding_temporary_peak_bytes\":" << write_temporary_peak
              << ",\"rebuild_encoding_temporary_peak_bytes\":" << rebuild_temporary_peak
              << ",\"shared_plus_encoding_peak_bound_bytes\":" << combined_bound
              << ",\"shared_mapping_bytes\":" << sizeof(SharedImages) << ",\"producer_cpu_ns\":" << producer_time
              << ",\"worker_cpu_ns\":" << resources[0] << ",\"producer_peak_rss_kib\":" << Rss()
              << ",\"worker_peak_rss_kib\":" << resources[1] << ",\"phases\":{";
    bool first = true;
    for (unsigned phase = 0; phase < PhaseCount; ++phase) {
        auto &s = samples[phase];
        if (s.empty())
            continue;
        std::sort(s.begin(), s.end());
        auto at = [&](std::size_t quantile) { return s[(s.size() * quantile + 999) / 1000 - 1]; };
        if (!first)
            std::cout << ',';
        first = false;
        std::cout << '"' << kPhases[phase] << "\":{\"p50\":" << at(500) << ",\"p99\":" << at(990)
                  << ",\"p999\":" << at(999) << '}';
    }
    std::sort(paired.begin(), paired.end(), [](const auto &a, const auto &b) { return a[0] < b[0]; });
    const auto tail_count = (paired.size() + 99) / 100;
    std::array<Number, 5> tail{};
    for (auto i = paired.size() - tail_count; i < paired.size(); ++i) {
        for (unsigned j = 0; j < tail.size(); ++j)
            tail[j] += paired[i][j];
    }
    std::cout << "},\"tail_samples\":" << tail_count << ",\"tail_sum_ns\":{";
    constexpr std::array<std::string_view, 5> names{ "end_to_end", "publish", "request_handoff", "worker_wall",
                                                     "response_handoff" };
    for (unsigned j = 0; j < tail.size(); ++j)
        std::cout << (j == 0 ? "" : ",") << '"' << names[j] << "\":" << tail[j];
    std::cout << "}}\n";
}

unsigned Parse(std::string_view text)
{
    unsigned value{};
    const auto end = text.data() + text.size();
    const auto result = std::from_chars(text.data(), end, value);
    Check(result.ec == std::errc{} && result.ptr == end, "expected unsigned argument");
    return value;
}

struct EmptyWorkload {
    std::size_t Write(SharedImages &, std::size_t &temporary_peak)
    {
        temporary_peak = 0;
        return 0;
    }
    Result Work(SharedImages &, std::size_t, Mode)
    {
        return {};
    }
    void Verify(SharedImages &, const Result &, Mode)
    {
    }
};

void Dispatch(int argc, char **argv)
{
    Check(argc == 5 || argc == 6,
          "usage: rpc_shared_layout_workload LAYOUT ITERATIONS PRODUCER_CPU WORKER_CPU [combined|direct|owned]");
    const std::string_view name = argv[1];
    const auto iterations = Parse(argv[2]), producer = Parse(argv[3]), worker = Parse(argv[4]);
    Mode mode = Mode::Combined;
    if (argc == 6) {
        const std::string_view value = argv[5];
        Check(value == "combined" || value == "direct" || value == "owned", "unknown workload mode");
        if (value == "direct")
            mode = Mode::Direct;
        else if (value == "owned")
            mode = Mode::Owned;
    }
    Check(iterations > 0 && iterations <= 100'000, "iterations out of range");
    if (name == "empty")
        Run(EmptyWorkload{}, iterations, producer, worker, mode);
    else if (name == "vector")
        Run(SequenceWorkload<false>{}, iterations, producer, worker, mode);
    else if (name == "list")
        Run(SequenceWorkload<true>{}, iterations, producer, worker, mode);
    else if (name == "boost-rows")
        Run(FormatWorkload{ BuildPreparedBoostRows, OpenBoostRows, {} }, iterations, producer, worker, mode);
    else if (name == "boost-columns")
        Run(FormatWorkload{ BuildPreparedBoostColumns, OpenBoostColumns, {} }, iterations, producer, worker, mode);
    else if (name == "arrow")
        Run(FormatWorkload{ BuildPreparedArrow, OpenArrow, {} }, iterations, producer, worker, mode);
    else if (name == "flatbuffers")
        Run(FormatWorkload{ BuildPreparedFlatbuffers, OpenFlatbuffers, {} }, iterations, producer, worker, mode);
    else if (name == "sorted-map")
        Run(MapWorkload<MapKind::Sorted>{}, iterations, producer, worker, mode);
    else if (name == "inline-hash")
        Run(MapWorkload<MapKind::Inline>{}, iterations, producer, worker, mode);
    else if (name == "dense-hash")
        Run(MapWorkload<MapKind::Indexed>{}, iterations, producer, worker, mode);
    else
        throw std::runtime_error("unknown layout");
}
}  // namespace
}  // namespace rpcbench::shared_layout

int main(int argc, char **argv)
{
    try {
        rpcbench::shared_layout::Dispatch(argc, argv);
        return 0;
    } catch (const std::exception &e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}

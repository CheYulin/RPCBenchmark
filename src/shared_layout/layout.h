#pragma once

#include <cstdint>
#include <memory>
#include <span>
#include <string_view>

namespace rpcbench::shared_layout {

struct Shape {
    std::uint32_t rows;
    std::uint32_t max_payload;
};

inline std::uint64_t IdAt(std::uint32_t row)
{
    return static_cast<std::uint64_t>(row) + 1;
}
inline std::uint64_t ValueAt(std::uint32_t row)
{
    return IdAt(row) * 3;
}
inline std::uint32_t PayloadLength(Shape shape, std::uint32_t row)
{
    if (shape.max_payload == 0 || shape.rows == 1)
        return shape.max_payload;
    return 1 + (row * 13u) % shape.max_payload;
}
inline std::uint8_t PayloadByte(std::uint32_t row, std::uint32_t offset)
{
    return static_cast<std::uint8_t>('a' + (row + offset * 7u) % 26);
}

struct Record {
    std::uint64_t id;
    std::uint64_t value;
    std::string_view payload;
};

inline constexpr std::uint32_t kGrowthBytes = 16;
inline constexpr char kGrowthByte = '~';

struct Growth {
    bool supported{};
    std::uint64_t moved_bytes{};
    std::uint32_t rewritten_offsets{};
};

class View {
public:
    virtual ~View() = default;
    virtual Record Read(std::uint32_t row) const = 0;
    virtual std::uint64_t Scan() const = 0;
    virtual void Update(std::uint32_t row, std::uint64_t value, std::uint8_t first_byte) = 0;
    virtual Growth Grow(std::uint32_t)
    {
        return {};
    }
};

using Build = std::size_t (*)(std::span<std::uint8_t>, Shape);
using PreparedBuild = std::size_t (*)(std::span<std::uint8_t>, Shape, std::span<const Record>, std::size_t *);
using Open = std::unique_ptr<View> (*)(std::span<std::uint8_t>, Shape);

std::size_t BuildBoostRows(std::span<std::uint8_t>, Shape);
std::size_t BuildPreparedBoostRows(std::span<std::uint8_t>, Shape, std::span<const Record>,
                                   std::size_t *temporary_peak = nullptr);
std::unique_ptr<View> OpenBoostRows(std::span<std::uint8_t>, Shape);
std::size_t BuildBoostColumns(std::span<std::uint8_t>, Shape);
std::size_t BuildPreparedBoostColumns(std::span<std::uint8_t>, Shape, std::span<const Record>,
                                      std::size_t *temporary_peak = nullptr);
std::unique_ptr<View> OpenBoostColumns(std::span<std::uint8_t>, Shape);
std::size_t BuildArrow(std::span<std::uint8_t>, Shape);
std::size_t BuildPreparedArrow(std::span<std::uint8_t>, Shape, std::span<const Record>,
                               std::size_t *temporary_peak = nullptr);
std::unique_ptr<View> OpenArrow(std::span<std::uint8_t>, Shape);
std::size_t BuildFlatbuffers(std::span<std::uint8_t>, Shape);
std::size_t BuildPreparedFlatbuffers(std::span<std::uint8_t>, Shape, std::span<const Record>,
                                     std::size_t *temporary_peak = nullptr);
std::unique_ptr<View> OpenFlatbuffers(std::span<std::uint8_t>, Shape);

}  // namespace rpcbench::shared_layout

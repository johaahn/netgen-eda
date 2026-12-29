#pragma once
#include <cstdint>
#include <string>
class KIID {
public:
    KIID() : m_value(0) {}
    explicit KIID(uint32_t v) : m_value(v) {}
    static KIID niluuid() { return KIID(); }
    static KIID nilm() { return KIID(); }
    bool IsNil() const { return m_value == 0; }
    bool operator==(const KIID& o) const { return m_value == o.m_value; }
    bool operator!=(const KIID& o) const { return m_value != o.m_value; }
    bool operator<(const KIID& o) const { return m_value < o.m_value; }
private:
    uint32_t m_value;
};

inline const KIID niluuid{};

#pragma once
#include <cstdint>
#include <string>
class NETINFO_ITEM {
public:
    int GetNetCode() const { return m_net; }
    void SetNetCode(int n) { m_net = n; }
    const std::string& GetNetname() const { return m_name; }
private:
    int m_net = 0;
    std::string m_name;
};
class NETCLASS {};
typedef NETCLASS* NETCLASSPTR;

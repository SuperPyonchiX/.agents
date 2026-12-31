#ifndef COMM_H
#define COMM_H

#include <cstdint>

class Comm {
public:
    static constexpr std::uint32_t kTimeoutMs = 500U;
    /** @brief 送信を始め、応答の期限を決める */
    void Send();
    /** @brief 応答の期限を過ぎたか */
    bool IsTimedOut() const;

private:
    std::uint32_t deadline_ = 0U;
};

#endif  // COMM_H

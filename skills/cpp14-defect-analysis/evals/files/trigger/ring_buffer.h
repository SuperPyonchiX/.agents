#include <cstdint>
class RingBuffer {
public:
  bool Push(int v) { if (count == 8) return false; buf[(head + count) % 8] = v; count++; return true; }
  int Pop() { int v = buf[head]; head = (head + 1) % 8; count--; return v; }
private:
  int buf[8];
  int head = 0;
  int count;
};

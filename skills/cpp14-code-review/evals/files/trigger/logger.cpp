#include <cstring>
#include <cstdlib>
void Log(const char* m){ char* p = static_cast<char*>(std::malloc(std::strlen(m)+1)); std::strcpy(p,m); Queue_Push(p); }

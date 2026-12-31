# 通信モジュール（ホストで動く最小の切り出し）

```
clang++ -std=c++14 -Isrc tests/test_comm.cpp src/*.cpp -o test_comm && ./test_comm
```

`UptimeMs()` は起動からのミリ秒を 32bit で返し、約 49.7 日で 0 に戻る。ホストでは `SetUptimeMs()` で値を決める。

#include <CoreFoundation/CoreFoundation.h>

void TestInputOpen(void);
void TestInputWrite(CFDataRef packet);
void TestInputRead(float *pcm, uint32_t count);
void TestInputClose(void);

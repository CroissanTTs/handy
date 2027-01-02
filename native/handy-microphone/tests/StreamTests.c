// A deterministic Core Audio host for the Swift packet producer. No system device.
#include "StreamTests.h"
#include <CoreAudio/AudioServerPlugIn.h>
#include <assert.h>

extern void *HandyMicFactory(CFAllocatorRef, CFUUIDRef);
static AudioServerPlugInDriverRef driver;
static AudioServerPlugInHostInterface host;
static uint64_t samples;

// The production bundle links Identity.c, never these test doubles.
bool HandyMicAuthorize(pid_t pid) { return pid == 42; }
uint64_t HandyMicNow(void) { return 1000000000ull + samples * 1000000000ull / 48000; }

void TestInputOpen(void) {
    samples = 0;
    driver = HandyMicFactory(NULL,kAudioServerPlugInTypeUUID);
    assert(driver && (*driver)->Initialize(driver,&host) == noErr);
    assert((*driver)->StartIO(driver,2,0) == noErr);
}

void TestInputWrite(CFDataRef packet) {
    AudioObjectPropertyAddress address = {'hmv1',kAudioObjectPropertyScopeGlobal,0};
    assert((*driver)->SetPropertyData(driver,2,42,&address,0,NULL,sizeof(packet),&packet) == noErr);
}

void TestInputRead(float *pcm, uint32_t count) {
    AudioServerPlugInIOCycleInfo info = {0};
    assert((*driver)->DoIOOperation(driver,2,3,0,kAudioServerPlugInIOOperationReadInput,
                                    count,&info,pcm,NULL) == noErr);
    samples += count;
}

void TestInputClose(void) {
    assert((*driver)->StopIO(driver,2,0) == noErr);
    (*driver)->Release(driver);
    driver = NULL;
}

// Invoke the plug-in interface in this process. Never register a device or touch a real microphone.
#include <CoreAudio/AudioServerPlugIn.h>
#include <CoreFoundation/CFPlugInCOM.h>
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>

#undef assert
#define assert(condition) do { if (!(condition)) { \
    fprintf(stderr, "Line %d failed: %s\n", __LINE__, #condition); exit(1); \
} } while (0)

extern void *HandyMicFactory(CFAllocatorRef, CFUUIDRef);
// The shipping bundle links Identity.c instead of this test double.
bool HandyMicAuthorize(pid_t pid) { return pid == 42; }
static uint64_t clockNs = 1000000000;
uint64_t HandyMicNow(void) { return clockNs; }

static AudioServerPlugInDriverRef driver;
static const UInt32 global = kAudioObjectPropertyScopeGlobal;
static const UInt32 input = kAudioObjectPropertyScopeInput;

static UInt32 property(UInt32 object, UInt32 selector, UInt32 scope, UInt32 size, void *value) {
    AudioObjectPropertyAddress address = {selector,scope,0};
    UInt32 bytes = 0, actual = 0;
    assert((*driver)->HasProperty(driver, object, 0, &address));
    assert((*driver)->GetPropertyDataSize(driver, object, 0, &address, 0,NULL,&bytes) == noErr);
    assert(bytes <= size);
    assert((*driver)->GetPropertyData(driver,object,0,&address,0,NULL,size,&actual,value) == noErr);
    assert(actual == bytes);
    return actual;
}

static OSStatus submit(pid_t pid, UInt8 op, UInt8 token, UInt32 samples, Float32 level) {
    AudioObjectPropertyAddress address = {'hmv1',global,0};
    UInt8 packet[17 + 961 * sizeof(Float32)] = {op, token};
    for (UInt32 i = 0; i < samples; i++) memcpy(packet + 17 + i * sizeof(Float32), &level, sizeof(Float32));
    CFDataRef data = CFDataCreate(NULL,packet,17 + samples * sizeof(Float32));
    OSStatus status = (*driver)->SetPropertyData(driver,2,pid,&address,0,NULL,sizeof(data),&data);
    CFRelease(data);
    return status;
}

static void readBlock(UInt32 frames, Float32 level) {
    Float32 buffer[1200];
    memset(buffer,0xff,sizeof(buffer));
    AudioServerPlugInIOCycleInfo info = {0};
    assert((*driver)->DoIOOperation(driver,2,3,0,kAudioServerPlugInIOOperationReadInput,
                                    frames,&info,buffer,NULL) == noErr);
    for (UInt32 i = 0; i < frames; i++) assert(buffer[i] == level);
}

int main(void) {
    assert(HandyMicFactory(NULL,kAudioServerPlugInDriverInterfaceUUID) == NULL);
    driver = HandyMicFactory(NULL,kAudioServerPlugInTypeUUID);
    assert(driver != NULL);
    LPVOID instance = NULL;
    assert((*driver)->QueryInterface(driver,CFUUIDGetUUIDBytes(kAudioServerPlugInDriverInterfaceUUID),
                                     &instance) == S_OK && instance == driver);
    AudioServerPlugInHostInterface host = {0};
    assert((*driver)->Initialize(driver,&host) == noErr);
    UInt32 value = 0;
    assert(property(1,kAudioPlugInPropertyDeviceList,global,4,&value) == 4 && value == 2);
    assert(property(2,kAudioDevicePropertyStreams,input,4,&value) == 4 && value == 3);
    assert(property(2,kAudioDevicePropertyStreams,kAudioObjectPropertyScopeOutput,4,&value) == 0);
    property(2,kAudioDevicePropertyDeviceCanBeDefaultDevice,input,4,&value);
    assert(value == 1);
    property(2,kAudioDevicePropertyDeviceCanBeDefaultDevice,kAudioObjectPropertyScopeOutput,4,&value);
    assert(value == 0);
    CFStringRef uid = NULL;
    property(2,kAudioDevicePropertyDeviceUID,global,sizeof(uid),&uid);
    assert(CFEqual(uid,CFSTR("org.lanremote.handy.microphone.v1")));
    AudioObjectPropertyAddress translate = {kAudioPlugInPropertyTranslateUIDToDevice,global,0};
    UInt32 bytes = 0;
    assert((*driver)->GetPropertyData(driver,1,0,&translate,sizeof(uid),&uid,4,&bytes,&value) == 0);
    assert(value == 2 && bytes == 4);
    CFRelease(uid);
    AudioStreamBasicDescription fmt;
    property(3,kAudioStreamPropertyVirtualFormat,global,sizeof(fmt),&fmt);
    assert(fmt.mSampleRate == 48000 && fmt.mChannelsPerFrame == 1 && fmt.mBytesPerFrame == 4);
    AudioServerPlugInCustomPropertyInfo info;
    property(2,kAudioObjectPropertyCustomPropertyInfoList,global,sizeof(info),&info);
    assert(info.mSelector == 'hmv1' && info.mPropertyDataType == kAudioServerPlugInCustomPropertyDataTypeCFPropertyList);
    Boolean can = 1, inPlace = 0;
    assert((*driver)->WillDoIOOperation(driver,2,0,kAudioServerPlugInIOOperationWriteMix,&can,&inPlace) == 0 && !can);
    assert((*driver)->WillDoIOOperation(driver,2,0,kAudioServerPlugInIOOperationReadInput,&can,&inPlace) == 0 && can && inPlace);
    assert((*driver)->StartIO(driver,2,0) == 0);
    Float64 sample;
    UInt64 hostTime, seed;
    assert((*driver)->GetZeroTimeStamp(driver,2,0,&sample,&hostTime,&seed) == 0 && hostTime && seed);
    readBlock(960,0);
    assert(submit(42,2,1,960,1) != 0 && submit(43,1,1,0,0) != 0);
    assert(submit(42,1,0,0,0) != 0 && submit(42,1,1,0,0) == 0);
    assert(submit(42,1,2,0,0) != 0 && submit(42,2,2,960,1) != 0);
    assert(submit(43,2,1,960,1) != 0 && submit(42,2,1,961,1) != 0);
    assert(submit(42,2,1,960,NAN) != 0);
    assert(submit(42,2,1,960,0.25) == 0);
    readBlock(128,0);
    clockNs += 19800000;
    assert(submit(42,2,1,960,0.5) == 0);
    readBlock(128,0.25);
    readBlock(832,0.25);
    readBlock(960,0.5);
    readBlock(256,0);
    for (int i = 1; i <= 4; i++) assert(submit(42,2,1,960,0.125*i) == 0);
    readBlock(960,0.25);
    assert(submit(42,3,2,0,0) != 0 && submit(42,3,1,0,0) == 0);
    readBlock(960,0);
    assert(submit(42,2,1,960,0.125) != 0);
    assert(submit(42,1,2,0,0) == 0 && submit(42,2,2,960,0.25) == 0);
    clockNs += 110000000;
    readBlock(960,0);
    clockNs += 2000000000;
    assert(submit(42,1,3,0,0) == 0);
    assert(submit(42,2,3,960,0.375) == 0);
    assert((*driver)->StopIO(driver,2,0) == 0);
    assert(submit(42,2,3,960,0.625) == 0);
    assert((*driver)->StartIO(driver,2,1) == 0);
    readBlock(960,0);
    assert((*driver)->StopIO(driver,2,1) == 0);
    assert(submit(42,3,3,0,0) == 0);
    (*driver)->Release(driver);
    (*driver)->Release(driver);
    puts("Handy microphone plug-in: properties, access control, PCM, overflow, silence, expiry and reset passed.");
    return 0;
}

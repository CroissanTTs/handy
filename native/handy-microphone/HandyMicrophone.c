// One input-only Core Audio device. No client HAL calls, network, files or hardware capture.
#include <CoreAudio/AudioServerPlugIn.h>
#include <CoreFoundation/CFPlugInCOM.h>
#include <mach/mach_time.h>
#include <math.h>
#include <os/lock.h>
#include <stdatomic.h>
#include <string.h>

extern bool HandyMicAuthorize(pid_t pid);
extern uint64_t HandyMicNow(void); // monotonic nanoseconds including sleep

typedef AudioServerPlugInDriverRef Driver;
typedef const AudioObjectPropertyAddress *Address;
enum { Plugin = kAudioObjectPlugInObject, Device = 2, Stream = 3, Ingress = 'hmv1',
       Frames = 960, Capacity = 3 * Frames, Period = 480, PacketHeader = 17 };
enum { Begin = 1, Samples = 2, End = 3 };
#define UID CFSTR("org.lanremote.handy.microphone.v1")
#define DEVICE_NAME CFSTR("Handy 麦克风")
static AudioServerPlugInDriverInterface methods;
static AudioServerPlugInDriverInterface *table = &methods;
static Driver const driver = &table;
static AudioServerPlugInHostRef host;
static atomic_uint references;
static atomic_bool active = true;
static atomic_uint clients;
static _Atomic uint64_t origin, seed;
static double periodTicks;
static const AudioStreamBasicDescription format = {
    48000, kAudioFormatLinearPCM, kAudioFormatFlagsNativeFloatPacked, 4, 1, 4, 1, 32, 0
};

// Non-realtime writers serialize here. ReadInput only ever tries the lock, then returns silence.
static os_unfair_lock lock = OS_UNFAIR_LOCK_INIT;
static struct {
    pid_t owner;
    UInt8 token[16];
    uint64_t updated;
    Float32 pcm[Capacity];
    unsigned head, count;
    bool primed;
} audio;

static void clearPCM(void) {
    memset(audio.pcm, 0, sizeof(audio.pcm));
    audio.count = audio.head = 0;
    audio.primed = false;
}

static OSStatus submit(pid_t pid, CFDataRef data) {
    if (pid <= 0 || !data || CFGetTypeID(data) != CFDataGetTypeID())
        return kAudioHardwareIllegalOperationError;
    CFIndex length = CFDataGetLength(data);
    if (length < PacketHeader) return kAudioHardwareBadPropertySizeError;
    const UInt8 *p = CFDataGetBytePtr(data);
    if ((p[0] != Samples && p[0] != Begin && p[0] != End) ||
        length != PacketHeader + (p[0] == Samples ? (CFIndex)(Frames * sizeof(Float32)) : 0) ||
        memcmp(p + 1, (UInt8[16]){0}, 16) == 0) return kAudioHardwareIllegalOperationError;
    if (p[0] == Begin && !HandyMicAuthorize(pid)) return kAudioHardwareIllegalOperationError;
    Float32 frame[Frames];
    if (p[0] == Samples) {
        memcpy(frame,p + PacketHeader,sizeof(frame));
        for (unsigned i = 0; i < Frames; i++) {
            if (!isfinite(frame[i])) return kAudioHardwareIllegalOperationError;
            if (frame[i] > 1) frame[i] = 1;
            if (frame[i] < -1) frame[i] = -1;
        }
    }
    OSStatus result = kAudioHardwareIllegalOperationError;
    os_unfair_lock_lock(&lock);
    uint64_t now = HandyMicNow();
    if (audio.owner && now - audio.updated > 1000000000ull) memset(&audio,0,sizeof(audio));
    if (p[0] == Begin && !audio.owner) {
        clearPCM();
        audio.owner = pid;
        memcpy(audio.token,p + 1,16);
        audio.updated = now;
        result = noErr;
    } else if (audio.owner == pid && !memcmp(audio.token,p + 1,16)) {
        if (p[0] == End) {
            memset(&audio,0,sizeof(audio));
            result = noErr;
        } else if (p[0] == Samples) {
            if (now - audio.updated > 60000000) clearPCM();
            audio.updated = now;
            // Never retain remote speech until a local application starts recording.
            if (clients && active) {
                if (audio.count + Frames > Capacity) {
                    audio.head = (audio.head + audio.count + Frames - Capacity) % Capacity;
                    audio.count = Capacity - Frames;
                }
                unsigned tail = (audio.head + audio.count) % Capacity;
                unsigned first = Capacity - tail < Frames ? Capacity - tail : Frames;
                memcpy(audio.pcm + tail,frame,first * sizeof(Float32));
                memcpy(audio.pcm,frame + first,(Frames - first) * sizeof(Float32));
                audio.count += Frames;
            }
            result = noErr;
        }
    }
    os_unfair_lock_unlock(&lock);
    return result;
}

static OSStatus readInput(Driver d, AudioObjectID device, AudioObjectID stream, UInt32 client,
                          UInt32 op, UInt32 frames, const AudioServerPlugInIOCycleInfo *info,
                          void *buffer, void *secondary) {
    if (d != driver || device != Device || stream != Stream) return kAudioHardwareBadObjectError;
    if (!buffer || op != kAudioServerPlugInIOOperationReadInput) return kAudioHardwareIllegalOperationError;
    memset(buffer,0,(size_t)frames * sizeof(Float32));
    if (os_unfair_lock_trylock(&lock)) {
        uint64_t age = HandyMicNow() - audio.updated;
        if (audio.count && age > 60000000) clearPCM();
        // Delay the first read by one packet to absorb normal LAN jitter. Refill after an underrun.
        if (!audio.count) audio.primed = false;
        else if (audio.count >= 2 * Frames || age >= 20000000) audio.primed = true;
        if (active && clients && audio.primed) {
            unsigned n = frames < audio.count ? frames : audio.count;
            unsigned first = n < Capacity - audio.head ? n : Capacity - audio.head;
            memcpy(buffer,audio.pcm + audio.head,first * sizeof(Float32));
            memcpy((Float32 *)buffer + first,audio.pcm,(n - first) * sizeof(Float32));
            memset(audio.pcm + audio.head,0,first * sizeof(Float32));
            memset(audio.pcm,0,(n - first) * sizeof(Float32));
            audio.head = (audio.head + n) % Capacity;
            audio.count -= n;
            if (n < frames) audio.primed = false;
        }
        os_unfair_lock_unlock(&lock);
    }
    return noErr;
}

static ULONG retainDriver(void *d) {
    return d == driver ? atomic_fetch_add(&references,1) + 1 : 0;
}

static ULONG releaseDriver(void *d) {
    if (d != driver) return 0;
    unsigned n = references;
    while (n && !atomic_compare_exchange_weak(&references,&n,n-1)) {}
    return n ? n-1 : 0;
}

static HRESULT query(void *d, REFIID uuid, LPVOID *out) {
    if (!out || d != driver) return E_POINTER;
    *out = NULL;
    CFUUIDRef id = CFUUIDCreateFromUUIDBytes(NULL,uuid);
    bool supported = CFEqual(id,IUnknownUUID) || CFEqual(id,kAudioServerPlugInDriverInterfaceUUID);
    CFRelease(id);
    if (!supported) return E_NOINTERFACE;
    retainDriver(d);
    *out = d;
    return S_OK;
}

__attribute__((visibility("default")))
void *HandyMicFactory(CFAllocatorRef allocator, CFUUIDRef type) {
    if (!type || !CFEqual(type,kAudioServerPlugInTypeUUID)) return NULL;
    retainDriver(driver);
    return driver;
}

static OSStatus initialize(Driver d, AudioServerPlugInHostRef h) {
    if (d != driver || !h) return kAudioHardwareBadObjectError;
    mach_timebase_info_data_t t;
    mach_timebase_info(&t);
    periodTicks = (1e9 * t.denom / t.numer) * Period / 48000.0;
    host = h;
    return noErr;
}

static OSStatus createDevice(Driver d, CFDictionaryRef desc, const AudioServerPlugInClientInfo *c,
                             AudioObjectID *id) { return kAudioHardwareUnsupportedOperationError; }
static OSStatus destroyDevice(Driver d, AudioObjectID device) { return kAudioHardwareUnsupportedOperationError; }
static OSStatus clientChange(Driver d, AudioObjectID device, const AudioServerPlugInClientInfo *c) {
    return d == driver && device == Device ? noErr : kAudioHardwareBadObjectError;
}
static OSStatus configuration(Driver d, AudioObjectID device, UInt64 change, void *data) {
    return kAudioHardwareUnsupportedOperationError;
}

static OSStatus copyValue(const void *value, UInt32 n, UInt32 capacity, UInt32 *size, void *out) {
    if (out && capacity < n) return kAudioHardwareBadPropertySizeError;
    if (out && n) memcpy(out,value,n);
    *size = n;
    return noErr;
}

static OSStatus property(Driver d, AudioObjectID id, Address a, UInt32 qs, const void *q,
                         UInt32 capacity, UInt32 *size, void *out) {
    if (d != driver || id < Plugin || id > Stream) return kAudioHardwareBadObjectError;
    if (!a || !size || a->mElement != kAudioObjectPropertyElementMain) return kAudioHardwareUnknownPropertyError;
    *size = 0;
    UInt32 selector = a->mSelector, scope = a->mScope;
    bool global = scope == kAudioObjectPropertyScopeGlobal;
    bool input = scope == kAudioObjectPropertyScopeInput;
    bool output = scope == kAudioObjectPropertyScopeOutput;
    if (!global && (id != Device || (!input && !output))) return kAudioHardwareUnknownPropertyError;
    #define VALUE(T, expr) do { T v = (expr); return copyValue(&v,sizeof(v),capacity,size,out); } while (0)
    #define TEXT(expr) do { \
        if (out && capacity < sizeof(CFTypeRef)) return kAudioHardwareBadPropertySizeError; \
        VALUE(CFTypeRef, out ? CFRetain(expr) : NULL); \
    } while (0)
    #define OBJECT(which) do { if (out && capacity < sizeof(UInt32)) return noErr; VALUE(UInt32,which); } while (0)
    if (selector == kAudioObjectPropertyOwnedObjects) {
        if (id == Plugin) OBJECT(Device);
        if (id == Device && !output) OBJECT(Stream);
        return noErr;
    }
    if (id == Device) {
        switch (selector) {
            case kAudioDevicePropertyStreams: if (output) return noErr; OBJECT(Stream);
            // Let the owner pick it manually for software that reads the system input.
            // Neither the application nor the component sets the default device.
            case kAudioDevicePropertyDeviceCanBeDefaultDevice: VALUE(UInt32,input ? 1 : 0);
            case kAudioDevicePropertyDeviceCanBeDefaultSystemDevice:
            case kAudioDevicePropertyLatency:
            case kAudioDevicePropertySafetyOffset: VALUE(UInt32,0);
            case kAudioObjectPropertyControlList: return noErr;
            case kAudioDevicePropertyPreferredChannelLayout:
                if (input) {
                    AudioChannelLayout layout = {.mChannelLayoutTag = kAudioChannelLayoutTag_Mono};
                    return copyValue(&layout,offsetof(AudioChannelLayout,mChannelDescriptions),capacity,size,out);
                }
        }
    }
    if (!global) return kAudioHardwareUnknownPropertyError;
    switch (selector) {
        case kAudioObjectPropertyBaseClass: VALUE(UInt32,kAudioObjectClassID);
        case kAudioObjectPropertyClass: VALUE(UInt32,id == Plugin ? kAudioPlugInClassID :
                                               id == Device ? kAudioDeviceClassID : kAudioStreamClassID);
        case kAudioObjectPropertyOwner: VALUE(UInt32,id == Plugin ? kAudioObjectUnknown :
                                               id == Device ? Plugin : Device);
        case kAudioObjectPropertyName: TEXT(DEVICE_NAME);
        case kAudioObjectPropertyManufacturer: TEXT(CFSTR("Handy"));
    }
    if (id == Plugin) {
        switch (selector) {
            case kAudioPlugInPropertyBundleID: TEXT(CFSTR("org.lanremote.handy.microphone"));
            case kAudioPlugInPropertyDeviceList: OBJECT(Device);
            case kAudioPlugInPropertyBoxList:
            case kAudioPlugInPropertyClockDeviceList: return noErr;
            case kAudioPlugInPropertyResourceBundle: TEXT(CFSTR(""));
            case kAudioPlugInPropertyTranslateUIDToDevice: {
                CFStringRef uid = NULL;
                if (out) {
                    if (!q || qs != sizeof(uid)) return kAudioHardwareBadPropertySizeError;
                    memcpy(&uid,q,sizeof(uid));
                }
                VALUE(UInt32,uid && CFEqual(uid,UID) ? Device : kAudioObjectUnknown);
            }
        }
    } else if (id == Device) {
        switch (selector) {
            case kAudioDevicePropertyDeviceUID: TEXT(UID);
            case kAudioDevicePropertyModelUID: TEXT(CFSTR("org.lanremote.handy.microphone"));
            case kAudioObjectPropertyModelName: TEXT(DEVICE_NAME);
            case kAudioDevicePropertyTransportType: VALUE(UInt32,kAudioDeviceTransportTypeVirtual);
            case kAudioDevicePropertyRelatedDevices: OBJECT(Device);
            case kAudioDevicePropertyClockDomain:
            case kAudioDevicePropertyIsHidden: VALUE(UInt32,0);
            case kAudioDevicePropertyClockAlgorithm: VALUE(UInt32,kAudioDeviceClockAlgorithmRaw);
            case kAudioDevicePropertyClockIsStable:
            case kAudioDevicePropertyDeviceIsAlive: VALUE(UInt32,1);
            case kAudioDevicePropertyDeviceIsRunning: VALUE(UInt32,clients > 0);
            case kAudioDevicePropertyNominalSampleRate: VALUE(Float64,48000);
            case kAudioDevicePropertyAvailableNominalSampleRates:
                VALUE(AudioValueRange,((AudioValueRange){48000,48000}));
            case kAudioDevicePropertyZeroTimeStampPeriod: VALUE(UInt32,Period);
            case kAudioObjectPropertyCustomPropertyInfoList:
                VALUE(AudioServerPlugInCustomPropertyInfo,((AudioServerPlugInCustomPropertyInfo){
                    Ingress,kAudioServerPlugInCustomPropertyDataTypeCFPropertyList,
                    kAudioServerPlugInCustomPropertyDataTypeNone}));
            case Ingress: {
                // The property is write-only with a fixed, non-sensitive version on read.
                if (out && capacity < sizeof(CFDataRef)) return kAudioHardwareBadPropertySizeError;
                VALUE(CFDataRef,out ? CFDataCreate(NULL,(UInt8[]){1},1) : NULL);
            }
        }
    } else if (id == Stream) {
        switch (selector) {
            case kAudioStreamPropertyIsActive: VALUE(UInt32,active);
            case kAudioStreamPropertyDirection:
            case kAudioStreamPropertyStartingChannel: VALUE(UInt32,1);
            case kAudioStreamPropertyTerminalType: VALUE(UInt32,kAudioStreamTerminalTypeMicrophone);
            case kAudioStreamPropertyLatency: VALUE(UInt32,0);
            case kAudioStreamPropertyVirtualFormat:
            case kAudioStreamPropertyPhysicalFormat: VALUE(AudioStreamBasicDescription,format);
            case kAudioStreamPropertyAvailableVirtualFormats:
            case kAudioStreamPropertyAvailablePhysicalFormats:
                VALUE(AudioStreamRangedDescription,((AudioStreamRangedDescription){format,{48000,48000}}));
        }
    }
    #undef TEXT
    #undef OBJECT
    #undef VALUE
    return kAudioHardwareUnknownPropertyError;
}

static Boolean has(Driver d, AudioObjectID id, pid_t pid, Address a) {
    UInt32 size;
    return property(d,id,a,0,NULL,0,&size,NULL) == noErr;
}
static OSStatus settable(Driver d, AudioObjectID id, pid_t pid, Address a, Boolean *result) {
    if (!has(d,id,pid,a)) return kAudioHardwareUnknownPropertyError;
    if (!result) return kAudioHardwareIllegalOperationError;
    *result = (id == Device && a->mSelector == Ingress) ||
              (id == Stream && a->mSelector == kAudioStreamPropertyIsActive);
    return noErr;
}
static OSStatus sizeOf(Driver d, AudioObjectID id, pid_t pid, Address a, UInt32 qs,
                       const void *q, UInt32 *size) {
    return property(d,id,a,qs,q,0,size,NULL);
}
static OSStatus get(Driver d, AudioObjectID id, pid_t pid, Address a, UInt32 qs, const void *q,
                    UInt32 capacity, UInt32 *size, void *out) {
    if (!out && capacity) return kAudioHardwareIllegalOperationError;
    return property(d,id,a,qs,q,capacity,size,out);
}
static OSStatus set(Driver d, AudioObjectID id, pid_t pid, Address a, UInt32 qs, const void *q,
                    UInt32 size, const void *value) {
    Boolean allowed = false;
    OSStatus error = settable(d,id,pid,a,&allowed);
    if (error != noErr) return error;
    if (!allowed || !value || qs) return kAudioHardwareIllegalOperationError;
    if (id == Device) {
        CFDataRef data;
        if (size != sizeof(data)) return kAudioHardwareBadPropertySizeError;
        memcpy(&data,value,size);
        return submit(pid,data);
    }
    UInt32 enabled;
    if (size != sizeof(enabled)) return kAudioHardwareBadPropertySizeError;
    memcpy(&enabled,value,size);
    os_unfair_lock_lock(&lock);
    bool changed = active != (enabled != 0);
    if (changed) {
        active = enabled != 0;
        clearPCM();
    }
    os_unfair_lock_unlock(&lock);
    if (changed && host && host->PropertiesChanged) host->PropertiesChanged(host,id,1,a);
    return noErr;
}

static OSStatus start(Driver d, AudioObjectID id, UInt32 client) {
    if (d != driver || id != Device) return kAudioHardwareBadObjectError;
    os_unfair_lock_lock(&lock);
    if (!clients) {
        clearPCM();
        origin = mach_absolute_time();
        seed++;
    }
    clients++;
    os_unfair_lock_unlock(&lock);
    return noErr;
}

static OSStatus stop(Driver d, AudioObjectID id, UInt32 client) {
    if (d != driver || id != Device) return kAudioHardwareBadObjectError;
    os_unfair_lock_lock(&lock);
    OSStatus status = clients ? noErr : kAudioHardwareIllegalOperationError;
    if (clients && --clients == 0) clearPCM();
    os_unfair_lock_unlock(&lock);
    return status;
}

static OSStatus timestamp(Driver d, AudioObjectID id, UInt32 client, Float64 *samples,
                          UInt64 *ticks, UInt64 *generation) {
    if (d != driver || id != Device) return kAudioHardwareBadObjectError;
    if (!samples || !ticks || !generation || !periodTicks) return kAudioHardwareIllegalOperationError;
    uint64_t since = origin;
    double periods = floor((mach_absolute_time() - since) / periodTicks);
    *samples = periods * Period;
    *ticks = since + (uint64_t)(periods * periodTicks);
    *generation = seed;
    return noErr;
}

static OSStatus will(Driver d, AudioObjectID id, UInt32 client, UInt32 op, Boolean *supported,
                     Boolean *inPlace) {
    if (d != driver || id != Device) return kAudioHardwareBadObjectError;
    if (supported) *supported = op == kAudioServerPlugInIOOperationReadInput;
    if (inPlace) *inPlace = true;
    return noErr;
}

static OSStatus boundary(Driver d, AudioObjectID id, UInt32 client, UInt32 op, UInt32 frames,
                         const AudioServerPlugInIOCycleInfo *info) {
    return d == driver && id == Device ? noErr : kAudioHardwareBadObjectError;
}

static AudioServerPlugInDriverInterface methods = {
    .QueryInterface = query, .AddRef = retainDriver, .Release = releaseDriver,
    .Initialize = initialize, .CreateDevice = createDevice, .DestroyDevice = destroyDevice,
    .AddDeviceClient = clientChange, .RemoveDeviceClient = clientChange,
    .PerformDeviceConfigurationChange = configuration, .AbortDeviceConfigurationChange = configuration,
    .HasProperty = has, .IsPropertySettable = settable, .GetPropertyDataSize = sizeOf,
    .GetPropertyData = get, .SetPropertyData = set, .StartIO = start, .StopIO = stop,
    .GetZeroTimeStamp = timestamp, .WillDoIOOperation = will, .BeginIOOperation = boundary,
    .DoIOOperation = readInput, .EndIOOperation = boundary
};

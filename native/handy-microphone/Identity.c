// Only the paired desktop receiver inside the same publisher's HandyMac can open a stream.
// This file is never linked into the synthetic test executable.
#include <Security/Security.h>
#include <time.h>
#include <stdbool.h>

#ifndef HANDY_MIC_TEAM
#error "The microphone component must be bound to the signing team of its containing app."
#endif

bool HandyMicAuthorize(pid_t pid) {
    if (pid <= 0) return false;
    CFNumberRef number = CFNumberCreate(NULL,kCFNumberSInt32Type,&pid);
    if (!number) return false;
    const void *key = kSecGuestAttributePid, *value = number;
    CFDictionaryRef attrs = CFDictionaryCreate(NULL,&key,&value,1,&kCFTypeDictionaryKeyCallBacks,
                                               &kCFTypeDictionaryValueCallBacks);
    CFRelease(number);
    if (!attrs) return false;
    SecCodeRef caller = NULL;
    SecRequirementRef rule = NULL;
    CFStringRef request = CFSTR("anchor apple generic and identifier \"org.lanremote.handy.mac\" "
                                "and certificate leaf[subject.OU] = \"" HANDY_MIC_TEAM "\"");
    bool trusted = SecRequirementCreateWithString(request,kSecCSDefaultFlags,&rule) == errSecSuccess &&
                   SecCodeCopyGuestWithAttributes(NULL,attrs,kSecCSDefaultFlags,&caller) == errSecSuccess &&
                   SecCodeCheckValidity(caller,kSecCSDefaultFlags,rule) == errSecSuccess;
    if (caller) CFRelease(caller);
    if (rule) CFRelease(rule);
    CFRelease(attrs);
    return trusted;
}

uint64_t HandyMicNow(void) {
    return clock_gettime_nsec_np(CLOCK_MONOTONIC_RAW);
}

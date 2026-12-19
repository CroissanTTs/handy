/* Standard UTF-8 bytes, never JNI's modified UTF-8 string representation.
 * Link against the unchanged Moonlight core already used by the stream. */
#include <jni.h>

extern int LiSendUtf8TextEvent(const char *text, unsigned int length);

JNIEXPORT void JNICALL Java_com_limelight_nvstream_jni_Utf8Bridge_sendBytes(
        JNIEnv *env, jclass cls, jbyteArray text) {
    if (!text) return;
    jsize length = (*env)->GetArrayLength(env, text);
    if (length <= 0 || length > 16384) return;
    jbyte *bytes = (*env)->GetByteArrayElements(env, text, 0);
    if (!bytes) return; /* JVM has already raised the allocation exception. */
    LiSendUtf8TextEvent((const char *)bytes, (unsigned int)length);
    (*env)->ReleaseByteArrayElements(env, text, bytes, JNI_ABORT);
}

#if defined(__ANDROID__) || defined(HANDY_TEST_TCP)
/* Android's bionic exposes getsockopt from libc. Keep the freestanding JNI
 * bridge usable even if the loader cannot resolve this optional capability.
 * Linux TCP_INFO has a stable prefix on all four Android ABIs. Read through
 * tcpi_rtt only: eight bytes of state/flags and sixteen 32-bit values.
 * The caller owns a temporary duplicate. Never change or close the socket. */
#ifdef HANDY_TEST_TCP
extern int handy_test_getsockopt(int, int, int, void *, unsigned int *);
#define getsockopt handy_test_getsockopt
#else
extern int getsockopt(int, int, int, void *, unsigned int *) __attribute__((weak));
#endif

JNIEXPORT jint JNICALL Java_com_limelight_control_DesktopTiming_smoothedMicros(
        JNIEnv *env, jclass cls, jint fd) {
    enum { IPPROTO_TCP = 6, TCP_INFO = 11, TCP_ESTABLISHED = 1 };
    unsigned int prefix[18], size = sizeof(prefix);
    if (fd < 0 ||
#ifndef HANDY_TEST_TCP
        !getsockopt ||
#endif
        getsockopt(fd, IPPROTO_TCP, TCP_INFO, prefix, &size) != 0 ||
        size < sizeof(prefix) || ((unsigned char *)prefix)[0] != TCP_ESTABLISHED ||
        prefix[17] == 0 || prefix[17] > 120000000U) return -1;
    return (jint)prefix[17];
}
#endif

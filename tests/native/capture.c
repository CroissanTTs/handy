#include <jni.h>
static unsigned char bytes[32768];
static int length;
/* Test DLL has no CRT state or initializers. */
int __stdcall DllMainCRTStartup(void *module, unsigned int reason, void *reserved) { return 1; }
int LiSendUtf8TextEvent(const char *text, unsigned int size) {
    if (size > sizeof(bytes)) return -1;
    length = (int)size;
    for (unsigned int i = 0; i < size; i++) bytes[i] = (unsigned char)text[i];
    return 0;
}
JNIEXPORT jbyteArray JNICALL Java_NativeUtf8BridgeTest_captured(JNIEnv *env, jclass cls) {
    jbyteArray result = (*env)->NewByteArray(env, length);
    if (result) (*env)->SetByteArrayRegion(env, result, 0, length, (const jbyte *)bytes);
    return result;
}

#ifdef HANDY_TEST_TCP
/* Isolated descriptors. Numeric ids represent socket states, not actual handles.
 * Both Internet address families use the same IPPROTO_TCP/TCP_INFO option. */
int handy_test_getsockopt(int fd, int level, int option, void *data, unsigned int *size) {
    if (level != 6 || option != 11 || *size != 72 || fd == 1) return -1;
    unsigned int *prefix = data;
    prefix[0] = fd == 2 ? 7 : 1;  /* TCP_CLOSE or TCP_ESTABLISHED */
    prefix[16] = 98000;
    switch (fd) {
        case 3: *size = 68; prefix[17] = 24000; break; /* tcpi_rtt truncated */
        case 4: prefix[17] = 29999; break;            /* IPv4 */
        case 5: prefix[17] = 0; break;
        case 6: prefix[17] = 120000; break;           /* IPv6 */
        case 7: prefix[17] = 0xffffffffu; break;
        default: prefix[17] = 54000;
    }
    return 0;
}
JNIEXPORT jint JNICALL Java_com_limelight_control_DesktopTiming_smoothedMicros(JNIEnv *, jclass, jint);
JNIEXPORT jint JNICALL Java_NativeUtf8BridgeTest_timing(JNIEnv *env, jclass cls, jint fd) {
    return Java_com_limelight_control_DesktopTiming_smoothedMicros(env, cls, fd);
}
#endif

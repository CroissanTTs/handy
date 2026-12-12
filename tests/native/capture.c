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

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

/* Platform ABI definitions for a freestanding JNI bridge. */
#ifndef LANREMOTE_JNI_MD_H
#define LANREMOTE_JNI_MD_H
#if defined(_WIN32)
#define JNIEXPORT __declspec(dllexport)
#define JNIIMPORT __declspec(dllimport)
#define JNICALL __stdcall
#else
#define JNIEXPORT __attribute__((visibility("default")))
#define JNIIMPORT
#define JNICALL
#endif
typedef signed char jbyte;
typedef int jint;
typedef long long jlong;
#endif

// Load ONLY the locally built component from the scratch package via CFPlugIn.
// Nothing is copied into /Library, and the running Core Audio service is not involved.
#include <CoreAudio/AudioServerPlugIn.h>
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

int main(int argc, char **argv) {
    assert(argc == 2);
    CFURLRef url = CFURLCreateFromFileSystemRepresentation(NULL,(const UInt8 *)argv[1],strlen(argv[1]),true);
    assert(url);
    CFPlugInRef plugin = CFPlugInCreate(NULL,url);
    assert(plugin);
    CFArrayRef ids = CFPlugInFindFactoriesForPlugInTypeInPlugIn(kAudioServerPlugInTypeUUID,plugin);
    assert(ids && CFArrayGetCount(ids) == 1);
    CFUUIDRef id = CFArrayGetValueAtIndex(ids,0);
    AudioServerPlugInDriverRef d = CFPlugInInstanceCreate(NULL,id,kAudioServerPlugInTypeUUID);
    assert(d);
    AudioServerPlugInHostInterface host = {0};
    assert((*d)->Initialize(d,&host) == noErr);
    AudioObjectPropertyAddress name = {kAudioObjectPropertyName,kAudioObjectPropertyScopeGlobal,0};
    UInt32 size = 0;
    CFStringRef label = NULL;
    assert((*d)->GetPropertyData(d,2,0,&name,0,NULL,sizeof(label),&size,&label) == noErr);
    assert(label && CFEqual(label,CFSTR("Handy 麦克风")));
    CFRelease(label);
    AudioObjectPropertyAddress input = {'hmv1',kAudioObjectPropertyScopeGlobal,0};
    UInt8 open[17] = {1,1};
    CFDataRef data = CFDataCreate(NULL,open,sizeof(open));
    assert((*d)->SetPropertyData(d,2,getpid(),&input,0,NULL,sizeof(data),&data) == kAudioHardwareIllegalOperationError);
    CFRelease(data);
    (*d)->Release(d);
    CFRelease(ids);
    CFRelease(plugin);
    CFRelease(url);
    puts("Bundled input: CFPlugIn discovery, device metadata and rejection of untrusted writer passed.");
    return 0;
}

# PyAV / FFmpeg binary provenance — private v0.6 proof of concept

Recorded 2026-12-11 from the installed Windows CPython 3.10 AMD64 wheel, its metadata, and pinned upstream build recipes. This is a component inventory and source locator, not a finding that all redistribution obligations are satisfied. No hardware API or codec probe was used to collect it. The application selects CPU `libx264`; bundled optional libraries are still listed even when the application does not use them.

## PyAV

- Distribution: `av==17.0.1`; wheel tag `cp310-cp310-win_amd64`; installed `METADATA` declares `License-Expression: BSD-3-Clause`.
- The unmodified installed BSD text is reproduced in [PyAV-LICENSE.txt](PyAV-LICENSE.txt). Copyright remains with the original committers.
- [PyAV v17.0.1 source](https://github.com/PyAV-Org/PyAV/tree/v17.0.1), [source archive](https://github.com/PyAV-Org/PyAV/archive/refs/tags/v17.0.1.tar.gz), [release / wheel downloads](https://github.com/PyAV-Org/PyAV/releases/tag/v17.0.1).
- Installed `WHEEL` identifies setuptools 82.0.1; `DELVEWHEEL` identifies delvewheel 1.12.0 and wheel repair against `C:\cibw\vendor\bin`. Installed metadata does not establish a separate wheel download URL or original wheel archive hash.

## Native binary build and source recipes

The versioned PyAV [wheel workflow](https://github.com/PyAV-Org/PyAV/blob/v17.0.1/.github/workflows/tests.yml) fetches its native dependencies using [ffmpeg-latest.json](https://github.com/PyAV-Org/PyAV/blob/v17.0.1/scripts/ffmpeg-latest.json). That file pins vendor release `8.0.1-5`; [fetch-vendor.py](https://github.com/PyAV-Org/PyAV/blob/v17.0.1/scripts/fetch-vendor.py) maps Windows AMD64 to `windows-x86_64`.

- Native binary archive: [ffmpeg-windows-x86_64.tar.gz, release 8.0.1-5](https://github.com/PyAV-Org/pyav-ffmpeg/releases/download/8.0.1-5/ffmpeg-windows-x86_64.tar.gz).
- [Pinned build repository](https://github.com/PyAV-Org/pyav-ffmpeg/tree/8.0.1-5), [build script with source URLs and expected SHA256s](https://github.com/PyAV-Org/pyav-ffmpeg/blob/8.0.1-5/scripts/build-ffmpeg.py), [build helper](https://github.com/PyAV-Org/pyav-ffmpeg/blob/8.0.1-5/scripts/cibuildpkg.py), [patch directory](https://github.com/PyAV-Org/pyav-ffmpeg/tree/8.0.1-5/patches), [build source archive](https://github.com/PyAV-Org/pyav-ffmpeg/archive/refs/tags/8.0.1-5.tar.gz).
- FFmpeg source: [ffmpeg-8.0.1.tar.xz](https://ffmpeg.org/releases/ffmpeg-8.0.1.tar.xz), recipe SHA256 `05ee0b03119b45c0bdb4df654b96802e909e0a752f72e4fe3794f487229e5a41`. The vendor's patches are additional corresponding-source material; the stock FFmpeg tarball alone does not describe the shipped patched build.

These pinned recipes identify the intended upstream inputs. The native archive/source trees have not been downloaded and rebuilt byte for byte in this task. A tag is not an immutable content hash. The per-DLL hashes below identify the actual installed files collected for this package.

## Important license metadata discrepancy

Installed `av._core.library_meta` reports `LGPL version 3 or later` for all seven FFmpeg libraries. This build's [FFmpeg configure patch](https://github.com/PyAV-Org/pyav-ffmpeg/blob/8.0.1-5/patches/ffmpeg.patch) moves `libx264` and `libx265` out of the GPL dependency list and into the version-3 list. That patch changes configure classification; it is not evidence of a separate license grant from those codec copyright holders.

[FFmpeg 8.0's own license documentation](https://ffmpeg.org/doxygen/8.0/md_LICENSE.html) classifies both external codecs as GPL and describes the effect on the combined FFmpeg build. Consequently the runtime LGPL string must not be presented as proof that this complete binary collection is LGPL-only. Exact grants and redistribution terms for the combination remain to be resolved before treating the package as cleared for public distribution. No such clearance is asserted here.

The pinned build script selects x264 commit `b35605ace3ddf7c1a5d67a2eb553f034aef41d55`; the same tag's README lists an older `32c3b801...` commit. This notice follows the executable build recipe and records that discrepancy rather than claiming the README proves the exact binary source.

## Dependency source and notice locators

Versions in this table are recipe versions, not independent runtime version checks, except where explicitly stated. Full archive license/NOTICE/PATENTS contents remain authoritative.

| Installed DLL family | Recipe version / source input | Upstream license / notice locator |
| --- | --- | --- |
| avcodec, avdevice, avfilter, avformat, avutil, swresample, swscale | [FFmpeg 8.0.1](https://ffmpeg.org/releases/ffmpeg-8.0.1.tar.xz), patched as above | [FFmpeg LGPLv3](https://github.com/FFmpeg/FFmpeg/blob/n8.0.1/COPYING.LGPLv3), [GPLv3](https://github.com/FFmpeg/FFmpeg/blob/n8.0.1/COPYING.GPLv3), [license overview](https://github.com/FFmpeg/FFmpeg/blob/n8.0.1/LICENSE.md); external GPL issue above |
| libx264-165 | [commit b35605ace3ddf7c1a5d67a2eb553f034aef41d55](https://code.videolan.org/videolan/x264/-/archive/b35605ace3ddf7c1a5d67a2eb553f034aef41d55/x264-b35605ace3ddf7c1a5d67a2eb553f034aef41d55.tar.bz2) | GPL license text: [VideoLAN COPYING](https://code.videolan.org/videolan/x264/-/blob/b35605ace3ddf7c1a5d67a2eb553f034aef41d55/COPYING), [readable source mirror](https://github.com/mirror/x264/blob/b35605ace3ddf7c1a5d67a2eb553f034aef41d55/COPYING) |
| libx265 | [x265 4.1](https://bitbucket.org/multicoreware/x265_git/downloads/x265_4.1.tar.gz) | Archive COPYING and source notices; [FFmpeg external-library classification](https://ffmpeg.org/doxygen/8.0/md_LICENSE.html) identifies GPL |
| libmp3lame-0 | [LAME 3.100](https://deb.debian.org/debian/pool/main/l/lame/lame_3.100.orig.tar.gz) | Archive COPYING / LGPL notices; [LAME project](https://lame.sourceforge.io/license.txt) |
| libogg-0 | [libogg 1.3.6](https://downloads.xiph.org/releases/ogg/libogg-1.3.6.tar.gz) | [BSD COPYING](https://github.com/xiph/ogg/blob/v1.3.6/COPYING) |
| libopus-0 | [Opus 1.6.1](https://ftp.osuosl.org/pub/xiph/releases/opus/opus-1.6.1.tar.gz) | [BSD COPYING and patent-license references](https://github.com/xiph/opus/blob/v1.6.1/COPYING) |
| libspeex-1 | [Speex 1.2.1](https://downloads.xiph.org/releases/speex/speex-1.2.1.tar.gz) | [BSD COPYING](https://github.com/xiph/speex/blob/Speex-1.2.1/COPYING) |
| libvorbis-0, libvorbisenc-2 | [Vorbis 1.3.7](https://ftp.osuosl.org/pub/xiph/releases/vorbis/libvorbis-1.3.7.tar.xz) | [BSD COPYING](https://github.com/xiph/vorbis/blob/v1.3.7/COPYING) |
| libdav1d | [dav1d 1.5.3](https://code.videolan.org/videolan/dav1d/-/archive/1.5.3/dav1d-1.5.3.tar.bz2) | [COPYING](https://code.videolan.org/videolan/dav1d/-/blob/1.5.3/COPYING) |
| libSvtAv1Enc | [SVT-AV1 3.1.2](https://gitlab.com/AOMediaCodec/SVT-AV1/-/archive/v3.1.2/SVT-AV1-v3.1.2.tar.bz2) | [LICENSE.md](https://gitlab.com/AOMediaCodec/SVT-AV1/-/blob/v3.1.2/LICENSE.md), accompanying patent notices |
| libvpx-1 | [libvpx 1.15.2](https://github.com/webmproject/libvpx/archive/refs/tags/v1.15.2.tar.gz) | [BSD LICENSE](https://github.com/webmproject/libvpx/blob/v1.15.2/LICENSE), PATENTS in source archive |
| libwebp, libwebpmux, libsharpyuv | [libwebp 1.5.0](https://github.com/webmproject/libwebp/archive/refs/tags/v1.5.0.tar.gz) | [BSD COPYING](https://github.com/webmproject/libwebp/blob/v1.5.0/COPYING), PATENTS in source archive |
| libopenh264-7 | [OpenH264 2.6.0](https://github.com/cisco/openh264/archive/refs/tags/v2.6.0.tar.gz) | [BSD LICENSE](https://github.com/cisco/openh264/blob/v2.6.0/LICENSE); no assumption that Cisco's separately distributed binary patent terms cover this vendor-built DLL |
| libopencore-amrnb-0, libopencore-amrwb-0 | [opencore-amr 0.1.6](https://downloads.sourceforge.net/project/opencore-amr/opencore-amr/opencore-amr-0.1.6.tar.gz) | Archive LICENSE / NOTICE; [FFmpeg documentation](https://ffmpeg.org/doxygen/8.0/md_LICENSE.html) identifies OpenCORE as Apache-2.0 |
| libvpl | [libvpl 2.16.0](https://github.com/intel/libvpl/archive/refs/tags/v2.16.0.tar.gz) | [MIT LICENSE](https://github.com/intel/libvpl/blob/v2.16.0/LICENSE) |
| libgcc_s_seh-1, libstdc++-6 | Copied from MSYS2/MinGW compiler directory by the recipe; exact package revision unverified | [GCC GPLv3 and runtime exception](https://gcc.gnu.org/onlinedocs/libstdc++/manual/license.html); matching compiler-package source and texts still needed |
| libwinpthread-1 | Copied from MSYS2/MinGW compiler directory; exact revision unverified | [MinGW-w64 winpthreads COPYING](https://github.com/mingw-w64/mingw-w64/blob/master/mingw-w64-libraries/winpthreads/COPYING); verify against exact package revision |
| libiconv-2 | Copied from MSYS2/MinGW compiler directory; exact revision unverified | [GNU libiconv](https://www.gnu.org/software/libiconv/); matching LGPL text/source version still needed |
| zlib1 | Copied from MSYS2/MinGW compiler directory; exact revision unverified | [zlib license](https://zlib.net/zlib_license.html); matching source version still needed |

The recipe also downloads libpng and codec API headers. No standalone libpng, NVENC or AMF DLL is present in the installed `av.libs` inventory. Headers and any statically included code require source-level notice review; absence of a standalone DLL does not establish absence of compiled material. GPU-related configure flags below describe the upstream build only; this application does not select them.

## Texts and evidence not yet collected in this notice task

Only PyAV's complete BSD license is copied alongside this notice. The installed wheel's license directory contains PyAV's LICENSE and author files, not a complete FFmpeg/native-library license collection. The license collector should not interpret that directory as covering all vendored DLLs.

Readily available authoritative text locations include the linked versioned FFmpeg LGPLv3/GPLv3 files, x264 COPYING, and each dependency's COPYING/LICENSE/NOTICE/PATENTS files above. Retain those actual texts and copyright notices when assembling a complete notice bundle. Resolve the patched FFmpeg GPL classification discrepancy, exact source/patch correspondence and the unversioned MSYS2 runtime inputs. A collection of upstream links does not itself replace corresponding-source or notice obligations. This private proof-of-concept inventory does not assert public-distribution readiness.

## Installed runtime snapshot

The following sections are transcribed directly from the installed files and PyAV metadata. SHA256 values refer to complete on-disk DLL contents, not the shorter delvewheel name suffixes.

`av.__version__`: 17.0.1; `av.ffmpeg_version_info`: 8.0.1

| FFmpeg library | Reported version | Reported license |
| --- | --- | --- |
| libavutil | 60.8.100 | LGPL version 3 or later |
| libavcodec | 62.11.100 | LGPL version 3 or later |
| libavformat | 62.3.100 | LGPL version 3 or later |
| libavdevice | 62.1.100 | LGPL version 3 or later |
| libavfilter | 11.4.100 | LGPL version 3 or later |
| libswscale | 9.1.100 | LGPL version 3 or later |
| libswresample | 6.1.100 | LGPL version 3 or later |

Reported configure command (all seven libraries report the same value):

```text
--disable-static --enable-shared --libdir=/c/cibw/vendor/lib --prefix=/c/cibw/vendor --disable-programs --disable-doc --disable-libxml2 --disable-lzma --disable-libtheora --disable-libfreetype --disable-libfontconfig --disable-libbluray --disable-libopenjpeg --enable-mediafoundation --enable-version3 --disable-alsa --disable-gnutls --enable-libdav1d --enable-libmp3lame --enable-libopencore-amrnb --enable-libopencore-amrwb --enable-libopus --enable-libspeex --enable-libsvtav1 --enable-libvorbis --enable-libvpx --enable-libwebp --enable-libopenh264 --disable-libxcb --enable-zlib --enable-libx264 --enable-libx265 --enable-nvenc --enable-nvdec --enable-amf --enable-libvpl --disable-encoder='avui,dca,mlp,opus,s302m,sonic,sonic_ls,truehd,vorbis' --disable-decoder=sonic --disable-libjack --disable-indev=jack
```

| Installed DLL | SHA256 |
| --- | --- |
| `avcodec-62-3940774d70936a4a2ea89886c85e9317.dll` | `45b2b9b08d077dacdcee9c77ecfb914b5f1d46848b413b5ca4678d06148c2204` |
| `avdevice-62-766e6dd5f8c7fd8d737de0ee962a3bfd.dll` | `364aed093fc79786a2c7ac8b0386884f6dc3e30ff331003e34d8c1047abb67b1` |
| `avfilter-11-f92a6b8cb3ef788fc4280b60af7ff6b5.dll` | `2891b36fe21b26d0e0be45ef3d6ae1fbe972ff48618aeb24684ef611b004ab94` |
| `avformat-62-2be7dd535524c05af04f1022f20ff113.dll` | `f707379f67f4e49b90d90117122707c8f4cf8a6f01acb25f5d2ca506c368b5d1` |
| `avutil-60-f9538342a3d3617535a6e391bd72c482.dll` | `ef3e71b806cd415302427ee642b6bcc02c62b430e5390b06d6cbda744ee28d45` |
| `libdav1d-2854208e7402bc0207d81c69183d2d55.dll` | `2854208e7402bc0207d81c69183d2d5533a94b9d5a990f060f10e000af6d5b35` |
| `libgcc_s_seh-1-3a8ef13ba1b41e1f6f0c464b6cc39141.dll` | `517ef321d5b30f66c2852a31e946834818ead0fca5e1c55bce2dc350b4a504e7` |
| `libiconv-2-ae7b916fbe4f07d00594ccf5b482cd92.dll` | `ae7b916fbe4f07d00594ccf5b482cd92869d240caf7abe4f2a5b6b769b1b0ac5` |
| `libmp3lame-0-a40e869d35020af0f107aa1ac8422722.dll` | `a40e869d35020af0f107aa1ac8422722626e253f4e0960b809b766c3eac408b2` |
| `libogg-0-3c0d59d85a7487ccfe2b7e3f1ec0a8e6.dll` | `3c0d59d85a7487ccfe2b7e3f1ec0a8e63482540e9ee392b430e5deaca71163e8` |
| `libopencore-amrnb-0-a12cef9e3ba1bd5045a731c65b6f09ea.dll` | `a12cef9e3ba1bd5045a731c65b6f09ea36ef91c6410a26c58369acaa80b642cb` |
| `libopencore-amrwb-0-cf5ea681342bef4ee8af3e51e6be55d7.dll` | `cf5ea681342bef4ee8af3e51e6be55d731a147dc624c099a29c62ceae68bb726` |
| `libopenh264-7-750382b3e9621d634b578275276a2ff7.dll` | `f080367db90874d7c678ae48be2d338ab19d984220f29e3165b81acec7a8363a` |
| `libopus-0-fb6521a3026e90bf1d367739ba9d7e1c.dll` | `fb6521a3026e90bf1d367739ba9d7e1cc764baf10ba98524af5bf129203cd837` |
| `libsharpyuv-01e2902fb55969a9ac20a3341865c1ef.dll` | `01e2902fb55969a9ac20a3341865c1ef6e538489665f8219569f9cf6dfcb64da` |
| `libspeex-1-ba4815f6ed79adf1b23cd127d9d8eaab.dll` | `ba4815f6ed79adf1b23cd127d9d8eaab8415fc1469c187c823157414c7ad6589` |
| `libstdc++-6-6ebbb912d64b3a5dab46558325e09937.dll` | `bb0fbf04006f6002d2106fee8c757b041aacf89878ed7ede0cbf634d43836e32` |
| `libSvtAv1Enc-fb4b3af5fd3747228b98cb4aefb94824.dll` | `fb4b3af5fd3747228b98cb4aefb94824532ef242a5452d2cb29fe79f31a71d73` |
| `libvorbis-0-8cd95dec6ff8998dc9f6dcfa8f2d7774.dll` | `0980f2dd165ca4636b4d1d1ceb8b4354fbf068d5b355366ed433d62eb9a11715` |
| `libvorbisenc-2-2f569ff7b44c838288ad93bb99e3a711.dll` | `54d50469281977f127abaecbf237360d6cd0c6014bf6434f9aeae6055103856b` |
| `libvpl-0ab370e90005ea546d35a470a4f868f5.dll` | `9251d0fbe6ca396f4b38d0e226cb0e287b401aed68fc169b7b0b8ceb7886e4ab` |
| `libvpx-1-9d6803226398ef2833bb80efd4316820.dll` | `e81366544ff038cb7e50a51b0785978ca8d618d2b115ead1155671dbfb61fd6a` |
| `libwebp-3b7b09eb07baa72c65eb22fd48b02534.dll` | `c3d5633292a28cd43132ad2d3fd0cc104dfc661264385dbde52fa813b622959d` |
| `libwebpmux-53ac7751e913f0e551cf8009d2a980b0.dll` | `b56af431c1428c09aaf341a9117592ef4ee697045ecbf89e239dab13fbc52871` |
| `libwinpthread-1-48c4238b59e26fb10619fa726758a7eb.dll` | `48c4238b59e26fb10619fa726758a7ebd4a1b097d253d5f5719203bd9a0fa300` |
| `libx264-165-a7a268a1f003004287007cd3db81cdbf.dll` | `a7a268a1f003004287007cd3db81cdbf7454f16e76127f7de3f772681661a781` |
| `libx265-69ce56c9697f2c7ef6b7218fe3c79e94.dll` | `cef00b468b1eb17b2f98faaca25283f6708a42de06a0efef4bd5e7f3d5d5e2d1` |
| `swresample-6-5c7b6591ccd2418794032a025b353420.dll` | `d0d413c026c1141f7c3501a71c59fafc33493e064d4fc2d9a6f3b419f46ff236` |
| `swscale-9-83e116b1f922de2417186c4b455a287a.dll` | `dbae8bf9c51096ce88fd87598ae65a91d7bff006b8237244449b3f62a3eec953` |
| `zlib1-29152992f0da46321a6677f166b0d3ff.dll` | `29152992f0da46321a6677f166b0d3ffa90875160a26944cd124b48b115be04a` |

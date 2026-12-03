/* a7r3_marker_plugin.c - TEST ONLY, not a feature. No UI, no imports.
 *
 * The flash loader dlopen()s the SD plugin. This plugin's constructor runs at that moment and writes
 * one marker file to /tmp_bt (tmpfs, RAM). Seeing the marker proves the chain SD -> loader -> dlopen
 * worked, without depending on any on-screen result. Raw ARM EABI svc syscalls only; no libc.
 *
 * Build (repo root). Same flags as tools/build_addon.py, minus the libc/libdl/libpthread links:
 *   clang --target=arm-linux-gnueabi -march=armv7-a -mfloat-abi=soft -shared -fPIC -O2 -fuse-ld=lld \
 *     -nostdlib -ffreestanding -fno-builtin -fno-exceptions -fno-unwind-tables \
 *     -fno-asynchronous-unwind-tables -fvisibility=hidden -Wall -Wextra -Werror -Wl,-z,now \
 *     -o build/a7r3_marker_plugin.so tools/test_plugin/a7r3_marker_plugin.c
 * Tested offline by tools/test_plugin/test_marker_plugin.py.
 */

#define NR_WRITE   4
#define NR_OPEN    5
#define NR_CLOSE   6

#define O_WRONLY   0x0001
#define O_CREAT    0x0040
#define O_TRUNC    0x0200

#define MARKER_PATH "/tmp_bt/a7r3_plugin_ran.txt"
#define MARKER_TEXT "A7R3_MARKER_PLUGIN_RAN\n"
#define PAD_BYTES   4096u   /* a7r3_loader_check_plugin() rejects images under 4096 bytes */

static long sc3(long nr, long a0, long a1, long a2)
{
    register long r7 __asm__("r7") = nr;
    register long r0 __asm__("r0") = a0;
    register long r1 __asm__("r1") = a1;
    register long r2 __asm__("r2") = a2;
    __asm__ volatile("svc #0" : "+r"(r0) : "r"(r1), "r"(r2), "r"(r7) : "memory");
    return r0;
}

/* Read-only padding that only raises the file size above the loader minimum. Never read. */
__attribute__((used)) static const unsigned char marker_pad[PAD_BYTES] = { 0x5a };

__attribute__((constructor, used))
static void marker_ctor(void)
{
    static const char path[] = MARKER_PATH;
    static const char text[] = MARKER_TEXT;
    long fd = sc3(NR_OPEN, (long)path, O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (fd < 0)
        return;
    sc3(NR_WRITE, fd, (long)text, (long)(sizeof(text) - 1));
    sc3(NR_CLOSE, fd, 0, 0);
}

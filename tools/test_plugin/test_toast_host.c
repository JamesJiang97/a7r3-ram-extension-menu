/* Host test for the transient status box in src/core/a7r3_fb.c (no camera, no /dev/mem).
 *
 * The real toast code is compiled by including a7r3_fb.c directly, so its statics are visible.
 * Framebuffers are host arrays, the clock is a mock, and the original ioctl is a counting stub.
 *
 * Build and run (from the repo root):
 *   cc -std=gnu99 -Wall -Wextra -Werror -O1 -g -fsanitize=address,undefined \
 *      -I src -I src/core -I src/modules tools/test_plugin/test_toast_host.c src/core/a7r3_draw.c \
 *      -o build/test_toast_host && ./build/test_toast_host
 */
/* The real a7r3_sys.h has an ARM "dsb" asm barrier, which a host x86 build cannot assemble.
 * Skip that header and provide the same declarations here (only what a7r3_fb.c uses). */
#define A7R3_SYS_H
#include <stddef.h>
#include <stdint.h>

#define A7R3_O_RDWR_SYNC 0x101002
#define A7R3_PROT_READ 1
#define A7R3_PROT_WRITE 2
#define A7R3_MAP_SHARED 1

static inline void a7r3_dsb(void) { __sync_synchronize(); }
int a7r3_open(const char *path, int flags, int mode);
int a7r3_close(int fd);
void *a7r3_mmap2(void *addr, size_t len, int prot, int flags, int fd, unsigned long pgoff);
int a7r3_munmap(void *addr, size_t len);
unsigned long a7r3_mod_base(const char *needle);
int a7r3_pm_readable(const void *p, unsigned len);
int a7r3_pm_writable(const void *p, unsigned len);
void a7r3_log_hex(const char *prefix, unsigned long v);
unsigned a7r3_now_ms(void);
void a7r3_nanosleep_ms(unsigned ms);
int a7r3_pb_focus_allow_stamp(void);

#include "../../src/core/a7r3_fb.c"

#include <stdio.h>
#include <string.h>

/* ---- mocks for the sys layer ---- */
static unsigned mock_now;
static unsigned mock_orig_calls;

unsigned a7r3_now_ms(void) { return mock_now; }
void a7r3_nanosleep_ms(unsigned ms) { (void)ms; }
int a7r3_open(const char *path, int flags, int mode) { (void)path; (void)flags; (void)mode; return -1; }
int a7r3_close(int fd) { (void)fd; return 0; }
void *a7r3_mmap2(void *addr, size_t len, int prot, int flags, int fd, unsigned long pgoff)
{ (void)addr; (void)len; (void)prot; (void)flags; (void)fd; (void)pgoff; return NULL; }
int a7r3_munmap(void *addr, size_t len) { (void)addr; (void)len; return 0; }
unsigned long a7r3_mod_base(const char *needle) { (void)needle; return 0; }
int a7r3_pm_readable(const void *p, unsigned len) { (void)p; (void)len; return 1; }
int a7r3_pm_writable(const void *p, unsigned len) { (void)p; (void)len; return 1; }
void a7r3_log_hex(const char *prefix, unsigned long v) { (void)prefix; (void)v; }
int a7r3_pb_focus_allow_stamp(void) { return 0; }

static int mock_ioctl(int fd, unsigned long req, unsigned long arg)
{
    (void)fd; (void)req; (void)arg;
    mock_orig_calls++;
    return 0;
}

/* ---- host framebuffers ---- */
static uint16_t host_flip_a[A7R3_FB_PIXELS];
static uint16_t host_flip_b[A7R3_FB_PIXELS];
static uint16_t host_ren[A7R3_FB_PIXELS];

static uint16_t pattern(unsigned x, unsigned y)
{
    return (uint16_t)((x * 7u + y * 13u + 3u) & 0xffffu);
}

static void fill_pattern(void)
{
    unsigned x, y;
    for (y = 0u; y < A7R3_FB_H; y++)
        for (x = 0u; x < A7R3_FB_W; x++) {
            host_flip_a[y * A7R3_FB_W + x] = pattern(x, y);
            host_flip_b[y * A7R3_FB_W + x] = pattern(x, y);
            host_ren[a7r3_morton_index(x, y)] = pattern(x, y);
        }
}

static int failures;

#define CHECK(cond, ...) do { \
    if (!(cond)) { failures++; printf("FAIL %s:%d: ", __FILE__, __LINE__); printf(__VA_ARGS__); printf("\n"); } \
} while (0)

static void present(unsigned at_ms)
{
    mock_now = at_ms;
    ioctl_hook_fn(0, 0xc0048211UL, 0UL);
}

static int region_is_pattern(void)
{
    unsigned x, y;
    for (y = 0u; y < TOAST_H; y++)
        for (x = 0u; x < TOAST_W; x++) {
            unsigned sx = TOAST_X + x, sy = TOAST_Y + y;
            if (host_flip_a[sy * A7R3_FB_W + sx] != pattern(sx, sy) ||
                host_flip_b[sy * A7R3_FB_W + sx] != pattern(sx, sy) ||
                host_ren[a7r3_morton_index(sx, sy)] != pattern(sx, sy))
                return 0;
        }
    return 1;
}

static const uint16_t EDGE = A7R3_RGBA4444(0xf, 0xb, 0x2, 0xf);
static const uint16_t BG = A7R3_RGBA4444(1, 1, 2, 0xf);

int main(void)
{
    g_fb_ok = 1;
    g_flip_va = host_flip_a;
    g_flip_vb = host_flip_b;
    g_ren_va = host_ren;
    g_orig_ioctl = mock_ioctl;

    /* T0: nothing pending -> pass-through, no framebuffer writes. */
    fill_pattern();
    present(0u);
    CHECK(mock_orig_calls == 1u, "pass-through must call the original ioctl");
    CHECK(region_is_pattern(), "no toast pending must not touch the box region");

    /* T1: show, first present paints the box and saves the native pixels under it. */
    a7r3_fb_toast_show("EXT LOADED", 2000u);
    present(1000u);
    CHECK(g_toast_on && g_toast_painted, "toast must be on and painted after the first present");
    CHECK(host_flip_a[TOAST_Y * A7R3_FB_W + TOAST_X] == EDGE, "top-left corner must be the border colour");
    CHECK(host_flip_b[TOAST_Y * A7R3_FB_W + TOAST_X] == EDGE, "flipB must get the border too");
    CHECK(host_ren[a7r3_morton_index(TOAST_X, TOAST_Y)] == EDGE, "render surface must get the border too");
    CHECK(host_flip_a[(TOAST_Y + 5u) * A7R3_FB_W + TOAST_X + 5u] == BG, "box interior must be the background colour");
    CHECK(host_flip_a[(TOAST_Y - 1u) * A7R3_FB_W + TOAST_X] == pattern(TOAST_X, TOAST_Y - 1u),
          "pixels just outside the box must be unchanged");
    CHECK(g_toast_under[0] == pattern(TOAST_X, TOAST_Y), "saved under-pixel must be the native value");

    /* T2: a later present keeps the box and must not re-save it as the native frame. */
    present(1500u);
    CHECK(g_toast_on, "toast must still be on before expiry");
    CHECK(host_flip_a[TOAST_Y * A7R3_FB_W + TOAST_X] == EDGE, "box must be repainted on later presents");
    CHECK(g_toast_under[0] == pattern(TOAST_X, TOAST_Y), "under-pixels must not be recaptured from our own box");

    /* T3: expiry restores the native pixels on all three surfaces. */
    present(3000u);
    CHECK(!g_toast_on && !g_toast_painted, "toast must be off after expiry");
    CHECK(region_is_pattern(), "expiry must restore the native pixels on flipA, flipB and render");

    /* T4: a new show while one is on: old box is restored first, then the new text is painted. */
    fill_pattern();
    a7r3_fb_toast_show("AB", 500u);
    present(4000u);
    CHECK(g_toast_on && g_toast_painted, "second toast must paint");
    a7r3_fb_toast_show("NEW ONE", 1000u);
    present(4100u);
    CHECK(g_toast_on, "replacement toast must be on");
    CHECK(g_toast_under[0] == pattern(TOAST_X, TOAST_Y),
          "replacement must save the native pixels, not the old box");
    CHECK(host_flip_a[TOAST_Y * A7R3_FB_W + TOAST_X] == EDGE, "replacement box must be painted");
    present(5100u);
    CHECK(!g_toast_on, "replacement must expire on its own timer");
    CHECK(region_is_pattern(), "after replacement expiry the native pixels must be back");

    /* T5: an over-long text is truncated and does not overflow the staging buffer (ASan checks it). */
    a7r3_fb_toast_show("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", 100u);
    present(6000u);
    CHECK(g_toast_on && strlen(g_toast_txt) < TOAST_TXT_MAX, "long text must be truncated to the buffer");
    present(6200u);
    CHECK(!g_toast_on && region_is_pattern(), "long text must also restore cleanly");

    /* T6: null text is ignored. */
    a7r3_fb_toast_show(NULL, 100u);
    CHECK(!g_toast_req, "null text must not raise a request");

    if (failures) {
        printf("%d check(s) failed\n", failures);
        return 1;
    }
    printf("toast host test: all checks passed\n");
    return 0;
}

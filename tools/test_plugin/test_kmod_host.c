/* Host test for the card-side kernel module gate in src/modules/a7r3_kmod.c.
 * No kernel, no SD card: init_module / delete_module / syslog / /proc/modules / the SD read are mocked.
 *
 * Checks: a7r3_fl4 is only loaded after the probe reports "verified X/X sites" (X >= 6) for its own run, with no
 * MISMATCH / unreadable line; every other path leaves the kernel untouched or unloads the probe again.
 *
 * Build and run (from the repo root):
 *   cc -std=gnu99 -Wall -Wextra -Werror -O1 -g -fsanitize=address,undefined -I src -I src/core -I src/modules \
 *      tools/test_plugin/test_kmod_host.c -o build/test_kmod_host && ./build/test_kmod_host
 */
#define A7R3_SYS_H
#include <stddef.h>
#include <stdint.h>

#define A7R3_O_RDONLY 0

long a7r3_sys4(long nr, long a1, long a2, long a3, long a4, long a5, long a6);
int a7r3_open(const char *path, int flags, int mode);
long a7r3_read(int fd, void *buf, size_t n);
int a7r3_close(int fd);
void a7r3_log_str(const char *s);
void a7r3_log_hex(const char *prefix, unsigned long v);

#include "../../src/modules/a7r3_kmod.c"

#include <stdio.h>
#include <string.h>

#define MOCK_LOG_CAP 8192u

/* ---- mock state ---- */
static char mock_klog[MOCK_LOG_CAP];
static unsigned mock_klog_len;
static char mock_out[1024];
static int probe_present;           /* probe image exists on the card */
static int probe_bad_elf;           /* probe image has e_machine != ARM */
static int fl4_present;
static int fl4_bad_elf;
static int probe_rc;                /* init_module result for the probe */
static int fl4_rc;                  /* init_module result for a7r3_fl4 */
static int fl4_appears;             /* init_module(fl4) succeeds but module not in /proc/modules */
static const char *probe_log;       /* kernel log lines the probe prints */
static int probe_loaded;
static int fl4_loaded;
static int init_calls;
static int probe_deletes;
static int fl4_deletes;
static int init_order[8];

static void klog_append(const char *s)
{
    size_t n = strlen(s);
    if (mock_klog_len + n < MOCK_LOG_CAP) {
        memcpy(mock_klog + mock_klog_len, s, n);
        mock_klog_len += (unsigned)n;
    }
}

static void out_append(const char *s)
{
    size_t have = strlen(mock_out);
    size_t n = strlen(s);
    if (have + n + 1u < sizeof(mock_out))
        memcpy(mock_out + have, s, n + 1u);
}

void a7r3_log_str(const char *s) { out_append(s); }
void a7r3_log_hex(const char *prefix, unsigned long v) { (void)v; out_append(prefix); }

static void build_image(uint8_t *img, unsigned n, int bad_machine)
{
    unsigned i;
    memset(img, 0, n);
    img[0] = 0x7f; img[1] = 'E'; img[2] = 'L'; img[3] = 'F';
    img[4] = 1; img[5] = 1;          /* ELFCLASS32, ELFDATA2LSB */
    img[16] = 1;                     /* ET_REL */
    img[18] = bad_machine ? 3 : 40;  /* EM_386 or EM_ARM */
    for (i = 52u; i < n; i++)
        img[i] = (uint8_t)(i * 7u);
}

/* ---- mocks for the card read and /proc ---- */
int a7r3_shutter_sfx_read_sd_file(const char *rel_path, uint8_t *buf, unsigned cap)
{
    if (strcmp(rel_path, KMOD_SD_PROBE_PATH) == 0) {
        if (!probe_present)
            return -1;
        build_image(buf, 3856u, probe_bad_elf);
        return 3856;
    }
    if (strcmp(rel_path, KMOD_SD_FL4_PATH) == 0) {
        if (!fl4_present)
            return -1;
        build_image(buf, 17408u < cap ? 17408u : cap, fl4_bad_elf);
        return (int)(17408u < cap ? 17408u : cap);
    }
    return -1;
}

static char mock_proc[256];
static unsigned mock_proc_len;
static unsigned mock_proc_pos;

int a7r3_open(const char *path, int flags, int mode)
{
    (void)flags; (void)mode;
    if (strcmp(path, "/proc/modules") != 0)
        return -1;
    mock_proc[0] = '\0';
    if (probe_loaded)
        strcat(mock_proc, "a7r3_lut_probe 3856 0 - Live 0x00000000\n");
    if (fl4_loaded)
        strcat(mock_proc, "a7r3_fl4 17408 0 - Live 0x00000000\n");
    strcat(mock_proc, "vfat 20000 1 - Live 0x00000000\n");
    mock_proc_len = (unsigned)strlen(mock_proc);
    mock_proc_pos = 0u;
    return 9;
}

long a7r3_read(int fd, void *buf, size_t n)
{
    size_t left, take;
    if (fd != 9)
        return -1;
    left = mock_proc_len - mock_proc_pos;
    take = n < left ? n : left;
    memcpy(buf, mock_proc + mock_proc_pos, take);
    mock_proc_pos += (unsigned)take;
    return (long)take;
}

int a7r3_close(int fd) { (void)fd; return 0; }

/* ---- mocked syscalls ---- */
long a7r3_sys4(long nr, long a1, long a2, long a3, long a4, long a5, long a6)
{
    (void)a4; (void)a5; (void)a6;
    if (nr == SYS_SYSLOG) {
        unsigned n = mock_klog_len;
        if (a1 != SYSLOG_READ_ALL)
            return -1;
        if ((unsigned long)a3 < n)
            n = (unsigned)a3;
        memcpy((void *)(uintptr_t)a2, mock_klog, n);
        return (long)n;
    }
    if (nr == SYS_INIT_MODULE) {
        int is_probe = (init_calls == 0);
        int rc = is_probe ? probe_rc : fl4_rc;
        (void)a2; (void)a3;
        if (init_calls < 8)
            init_order[init_calls] = is_probe ? 1 : 2;
        init_calls++;
        if (is_probe) {
            if (rc == 0) {
                probe_loaded = 1;
                klog_append(probe_log);
            }
        } else if (rc == 0 && fl4_appears) {
            fl4_loaded = 1;
        }
        return rc == 0 ? 0 : (long)rc;
    }
    if (nr == SYS_DELETE_MODULE) {
        const char *name = (const char *)(uintptr_t)a1;
        if (strcmp(name, KMOD_PROBE_NAME) == 0) {
            probe_deletes++;
            probe_loaded = 0;
            return 0;
        }
        if (strcmp(name, KMOD_FL4_NAME) == 0) {
            fl4_deletes++;
            fl4_loaded = 0;
            return 0;
        }
        return -2;
    }
    return -1;
}

/* ---- scenario helpers ---- */
static int failures;

#define CHECK(cond, ...) do { \
    if (!(cond)) { failures++; printf("FAIL %s:%d: ", __FILE__, __LINE__); printf(__VA_ARGS__); printf("\n"); } \
} while (0)

static const char *LOG_GOOD =
    "<6>a7r3_lut_probe: syms sct=c0008000 vm=c0100000 vf=c0100010 cap=c0200000 cfu=c0300000 sm=c0400000 cpu=c0500000 pkr=c0600000\n"
    "<6>a7r3_lut_probe: av-cam @635c6000 head=01020304 05060708\n"
    "<6>a7r3_lut_probe: ORIL @635c6004 MATCH (4B)\n"
    "<6>a7r3_lut_probe: COORD_VA @63d7dd12 MATCH (12B)\n"
    "<6>a7r3_lut_probe: GRID_VA @63d80826 MATCH (12B)\n"
    "<6>a7r3_lut_probe: PGAMMA_VA @63da8dcc MATCH (14B)\n"
    "<6>a7r3_lut_probe: GAMMA_SITE @63db22d8 MATCH (4B)\n"
    "<6>a7r3_lut_probe: GAMMA_CAVE @63db7984 MATCH (12B)\n"
    "<6>a7r3_lut_probe: verified 6/6 sites\n";

static const char *LOG_5OF6 =
    "<6>a7r3_lut_probe: syms sct=c0008000 vm=c0100000\n"
    "<6>a7r3_lut_probe: GAMMA_CAVE @63db7984 MISMATCH byte[0]=01 expect=00\n"
    "<6>a7r3_lut_probe: verified 5/6 sites\n";

static const char *LOG_5OF6_CLEAN =
    "<6>a7r3_lut_probe: syms sct=c0008000 vm=c0100000\n"
    "<6>a7r3_lut_probe: ORIL @635c6004 MATCH (4B)\n"
    "<6>a7r3_lut_probe: verified 5/6 sites\n";

static const char *LOG_MISMATCH_6 =
    "<6>a7r3_lut_probe: syms sct=c0008000\n"
    "<6>a7r3_lut_probe: PGAMMA_VA @63da8dcc MISMATCH byte[3]=ff expect=0e\n"
    "<6>a7r3_lut_probe: verified 6/6 sites\n";

static const char *LOG_UNREADABLE =
    "<6>a7r3_lut_probe: syms sct=c0008000\n"
    "<6>a7r3_lut_probe: av-cam @635c6000 unreadable via probe_kernel_read\n"
    "<6>a7r3_lut_probe: verified 6/6 sites\n";

static const char *LOG_STALE_BAD =
    "<6>a7r3_lut_probe: syms sct=c0008000\n"
    "<6>a7r3_lut_probe: ORIL @635c6004 MISMATCH byte[0]=00 expect=4f\n"
    "<6>a7r3_lut_probe: verified 5/6 sites\n";

static const char *LOG_10OF10 =
    "<6>a7r3_lut_probe: syms sct=c0008000 vm=c0100000\n"
    "<6>a7r3_lut_probe: BULB14 @635c6000 MATCH_ORIG (96B)\n"
    "<6>a7r3_lut_probe: SA_ASPECT @635c7000 MATCH_ORIG (8B)\n"
    "<6>a7r3_lut_probe: verified 10/10 sites\n";

static const char *LOG_9OF10_CLEAN =
    "<6>a7r3_lut_probe: syms sct=c0008000 vm=c0100000\n"
    "<6>a7r3_lut_probe: BULB14 @635c6000 MATCH_ORIG (96B)\n"
    "<6>a7r3_lut_probe: verified 9/10 sites\n";

static const char *LOG_12OF10 =
    "<6>a7r3_lut_probe: syms sct=c0008000 vm=c0100000\n"
    "<6>a7r3_lut_probe: verified 12/10 sites\n";

static const char *LOG_5OF5 =
    "<6>a7r3_lut_probe: syms sct=c0008000 vm=c0100000\n"
    "<6>a7r3_lut_probe: verified 5/5 sites\n";

static void reset(void)
{
    memset(mock_klog, 0, sizeof(mock_klog));
    mock_klog_len = 0u;
    memset(mock_out, 0, sizeof(mock_out));
    probe_present = 1;
    probe_bad_elf = 0;
    fl4_present = 1;
    fl4_bad_elf = 0;
    probe_rc = 0;
    fl4_rc = 0;
    fl4_appears = 1;
    probe_log = LOG_GOOD;
    probe_loaded = 0;
    fl4_loaded = 0;
    init_calls = 0;
    probe_deletes = 0;
    fl4_deletes = 0;
    memset(init_order, 0, sizeof(init_order));
}

static int has(const char *needle)
{
    return strstr(mock_out, needle) != NULL;
}

int main(void)
{
    int ret;

    /* S1: a7r3_fl4 already loaded -> nothing happens. */
    reset();
    fl4_loaded = 1;
    ret = a7r3_kmod_ensure_fl4();
    CHECK(ret == 1, "S1: already loaded must return 1");
    CHECK(init_calls == 0, "S1: no init_module when already loaded");
    CHECK(has("SDK_KMOD=ALREADY"), "S1: log must say ALREADY");

    /* S2: no probe on the card -> nothing is loaded. */
    reset();
    probe_present = 0;
    ret = a7r3_kmod_ensure_fl4();
    CHECK(ret == 0 && init_calls == 0, "S2: missing probe must load nothing");
    CHECK(has("SDK_KMOD=NO_PROBE"), "S2: log must say NO_PROBE");

    /* S3: probe image is not an ARM ELF -> rejected before any init_module. */
    reset();
    probe_bad_elf = 1;
    ret = a7r3_kmod_ensure_fl4();
    CHECK(ret == 0 && init_calls == 0, "S3: non-ARM probe must be rejected before loading");

    /* S4: happy path: probe 6/6, probe unloaded, a7r3_fl4 loaded. */
    reset();
    ret = a7r3_kmod_ensure_fl4();
    CHECK(ret == 1, "S4: happy path must return 1");
    CHECK(init_calls == 2, "S4: exactly two init_module calls (probe, fl4), got %d", init_calls);
    CHECK(init_order[0] == 1 && init_order[1] == 2, "S4: probe must load before fl4");
    CHECK(probe_deletes >= 1 && !probe_loaded, "S4: probe must be unloaded after the gate");
    CHECK(fl4_loaded, "S4: a7r3_fl4 must be loaded");
    CHECK(has("SDK_KMOD=FL4_OK"), "S4: log must say FL4_OK");

    /* S5: probe reports 5/6 -> fl4 must not load; probe is still unloaded. */
    reset();
    probe_log = LOG_5OF6;
    ret = a7r3_kmod_ensure_fl4();
    CHECK(ret == 0 && init_calls == 1, "S5: 5/6 must stop after the probe (init_calls=%d)", init_calls);
    CHECK(!fl4_loaded && !probe_loaded, "S5: fl4 absent and probe unloaded");
    CHECK(has("SDK_KMOD=PROBE_FAIL"), "S5: log must say PROBE_FAIL");

    /* S5b: a clean 5/6 run (no bad lines) must still block: the 6/6 requirement itself is checked. */
    reset();
    probe_log = LOG_5OF6_CLEAN;
    ret = a7r3_kmod_ensure_fl4();
    CHECK(ret == 0 && !fl4_loaded, "S5b: clean 5/6 must block fl4");

    /* S5c: a clean 10/10 run (the current probe, 10 sites) must pass. */
    reset();
    probe_log = LOG_10OF10;
    ret = a7r3_kmod_ensure_fl4();
    CHECK(ret == 1 && fl4_loaded, "S5c: clean 10/10 must load fl4");

    /* S5d: 9/10 must block fl4 (every site must match, not just most). */
    reset();
    probe_log = LOG_9OF10_CLEAN;
    ret = a7r3_kmod_ensure_fl4();
    CHECK(ret == 0 && !fl4_loaded, "S5d: clean 9/10 must block fl4");

    /* S5e: X greater than Y is malformed and must block fl4. */
    reset();
    probe_log = LOG_12OF10;
    ret = a7r3_kmod_ensure_fl4();
    CHECK(ret == 0 && !fl4_loaded, "S5e: 12/10 must block fl4");

    /* S5f: fewer than 6 sites (even all matching) must block fl4. */
    reset();
    probe_log = LOG_5OF5;
    ret = a7r3_kmod_ensure_fl4();
    CHECK(ret == 0 && !fl4_loaded, "S5f: 5/5 must block fl4");

    /* S6: 6/6 but a MISMATCH line in the same run -> fail. */
    reset();
    probe_log = LOG_MISMATCH_6;
    ret = a7r3_kmod_ensure_fl4();
    CHECK(ret == 0 && !fl4_loaded, "S6: MISMATCH in the probe run must block fl4");

    /* S7: an unreadable site -> fail. */
    reset();
    probe_log = LOG_UNREADABLE;
    ret = a7r3_kmod_ensure_fl4();
    CHECK(ret == 0 && !fl4_loaded, "S7: unreadable site must block fl4");

    /* S8: a stale bad run in the ring buffer does not block a fresh 6/6 run. */
    reset();
    klog_append(LOG_STALE_BAD);
    ret = a7r3_kmod_ensure_fl4();
    CHECK(ret == 1 && fl4_loaded, "S8: fresh 6/6 must pass even after a stale bad run");

    /* S9: probe init_module fails -> stop. */
    reset();
    probe_rc = -1;
    ret = a7r3_kmod_ensure_fl4();
    CHECK(ret == 0 && init_calls == 1 && !fl4_loaded, "S9: failed probe load must stop");

    /* S10: fl4 init_module fails -> not loaded. */
    reset();
    fl4_rc = -1;
    ret = a7r3_kmod_ensure_fl4();
    CHECK(ret == 0 && !fl4_loaded, "S10: failed fl4 load must return 0");
    CHECK(has("SDK_KMOD_FL4_RC="), "S10: log must record the fl4 return code");

    /* S11: fl4 init succeeds but the module does not show in /proc/modules -> 0. */
    reset();
    fl4_appears = 0;
    ret = a7r3_kmod_ensure_fl4();
    CHECK(ret == 0, "S11: missing fl4 in /proc/modules must return 0");
    CHECK(has("SDK_KMOD=FL4_MISSING"), "S11: log must say FL4_MISSING");

    /* S12: no a7r3_fl4.ko on the card -> probe runs, fl4 absent, probe unloaded. */
    reset();
    fl4_present = 0;
    ret = a7r3_kmod_ensure_fl4();
    CHECK(ret == 0 && init_calls == 1 && !probe_loaded, "S12: missing fl4 file must stop after probe");
    CHECK(has("SDK_KMOD=NO_FL4"), "S12: log must say NO_FL4");

    /* S13: a left-over probe from an earlier run is unloaded before the fresh one is loaded. */
    reset();
    probe_loaded = 1;
    ret = a7r3_kmod_ensure_fl4();
    CHECK(ret == 1, "S13: leftover probe must not block the run");
    CHECK(probe_deletes >= 2, "S13: leftover probe must be unloaded first, got %d deletes", probe_deletes);

    if (failures) {
        printf("%d check(s) failed\n", failures);
        return 1;
    }
    printf("kmod host test: all checks passed\n");
    return 0;
}

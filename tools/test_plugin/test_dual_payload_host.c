/* Host test for the histogram (dual HUD) payload source selection in src/modules/a7r3_dual_hud.c.
 * No camera, no /dev/mem, no SD card: /tmp_bt and the SD read are mocked in memory.
 *
 *   /tmp_bt/dual_hud_payload.bin  -> mock_tmp_img  (mock_tmp_len == 0 means absent)
 *   A7R3EXT\DUALHUD.BIN on a card -> mock_sd_img   (mock_sd_len == 0 means absent)
 *
 * Checks: /tmp_bt wins when valid; the SD card is used when /tmp_bt is missing or bad;
 * magic, length, checksum and trailing-byte errors are rejected on both sources.
 * If build/dual_hud_payload.bin exists, it is also accepted as a /tmp_bt image.
 *
 * Build and run (from the repo root):
 *   cc -std=gnu99 -Wall -Wextra -Werror -O1 -g -fsanitize=address,undefined \
 *      -I src -I src/core -I src/modules tools/test_plugin/test_dual_payload_host.c \
 *      -o build/test_dual_payload_host && ./build/test_dual_payload_host
 */
/* The real a7r3_sys.h has an ARM "dsb" asm barrier, which a host x86 build cannot assemble.
 * Skip that header and provide the same declarations here (only what a7r3_dual_hud.c uses). */
#define A7R3_SYS_H
#include <stddef.h>
#include <stdint.h>

#define A7R3_O_RDONLY 0

static inline void a7r3_dsb(void) { __sync_synchronize(); }
int a7r3_open(const char *path, int flags, int mode);
long a7r3_read(int fd, void *buf, size_t n);
int a7r3_close(int fd);
unsigned long a7r3_mod_base(const char *needle);
int a7r3_pm_writable(const void *p, unsigned len);
void a7r3_log_str(const char *s);
void a7r3_log_hex(const char *prefix, unsigned long v);
void a7r3_nanosleep_ms(unsigned ms);

#include "../../src/modules/a7r3_dual_hud.c"

#include <stdio.h>
#include <string.h>

/* ---- mocks ---- */
static uint8_t mock_tmp_img[DUAL_HUD_BIN_TOTAL_LEN + 16u];
static unsigned mock_tmp_len;
static uint8_t mock_sd_img[DUAL_HUD_BIN_TOTAL_LEN + 16u];
static unsigned mock_sd_len;
static unsigned mock_sd_calls;
static unsigned mock_tmp_pos;
static int mock_tmp_open;
static char mock_log[512];

static void mock_log_append(const char *s)
{
    size_t have = strlen(mock_log);
    size_t add = strlen(s);
    if (have + add + 1u < sizeof(mock_log)) {
        memcpy(mock_log + have, s, add + 1u);
    }
}

int a7r3_open(const char *path, int flags, int mode)
{
    (void)flags;
    (void)mode;
    if (strcmp(path, DUAL_HUD_BIN_PATH) != 0 || mock_tmp_len == 0u)
        return -1;
    mock_tmp_pos = 0u;
    mock_tmp_open = 1;
    return 7;
}

long a7r3_read(int fd, void *buf, size_t n)
{
    size_t left;
    size_t take;

    if (fd != 7 || !mock_tmp_open)
        return -1;
    left = (size_t)mock_tmp_len - (size_t)mock_tmp_pos;
    take = n < left ? n : left;
    memcpy(buf, mock_tmp_img + mock_tmp_pos, take);
    mock_tmp_pos += (unsigned)take;
    return (long)take;
}

int a7r3_close(int fd)
{
    (void)fd;
    mock_tmp_open = 0;
    return 0;
}

/* The real function (a7r3_shutter_sfx.c) returns at most cap bytes, so a longer file shows up as cap. */
int a7r3_shutter_sfx_read_sd_file(const char *rel_path, uint8_t *buf, unsigned cap)
{
    unsigned n;

    mock_sd_calls++;
    if (strcmp(rel_path, "A7R3EXT\\DUALHUD.BIN") != 0 || mock_sd_len == 0u)
        return -1;
    n = mock_sd_len < cap ? mock_sd_len : cap;
    memcpy(buf, mock_sd_img, n);
    return (int)n;
}

unsigned long a7r3_mod_base(const char *needle)
{
    (void)needle;
    return 0ul;
}

int a7r3_pm_writable(const void *p, unsigned len)
{
    (void)p;
    (void)len;
    return 1;
}

void a7r3_log_str(const char *s)
{
    mock_log_append(s);
}

void a7r3_log_hex(const char *prefix, unsigned long v)
{
    (void)v;
    mock_log_append(prefix);
}

void a7r3_nanosleep_ms(unsigned ms)
{
    (void)ms;
}

void a7r3_pb_focus_on_disp_mode(int mode)
{
    (void)mode;
}

/* ---- helpers ---- */
static int failures;

#define CHECK(cond, ...) do { \
    if (!(cond)) { failures++; printf("FAIL %s:%d: ", __FILE__, __LINE__); printf(__VA_ARGS__); printf("\n"); } \
} while (0)

static void put_le32(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)v;
    p[1] = (uint8_t)(v >> 8);
    p[2] = (uint8_t)(v >> 16);
    p[3] = (uint8_t)(v >> 24);
}

/* Build a well-formed image: DHUD header, length field, FNV-1a checksum over the payload. */
static unsigned build_image(uint8_t *dst, unsigned seed)
{
    unsigned i;
    uint8_t *pl = dst + 12u;

    for (i = 0u; i < DUAL_HUD_PAYLOAD_LEN; i++)
        pl[i] = (uint8_t)(seed * 131u + i * 7u + (i >> 3));
    put_le32(dst, DUAL_HUD_BIN_MAGIC);
    put_le32(dst + 4u, DUAL_HUD_PAYLOAD_LEN);
    put_le32(dst + 8u, dual_fnv1a32(pl, DUAL_HUD_PAYLOAD_LEN));
    return DUAL_HUD_BIN_TOTAL_LEN;
}

static void reset_mocks(void)
{
    mock_tmp_len = 0u;
    mock_sd_len = 0u;
    mock_sd_calls = 0u;
    mock_log[0] = '\0';
    memset(g_dual_level_rec.payload, 0, sizeof(g_dual_level_rec.payload));
    g_dual_level_rec.tag = 0xffffffffu;
}

static int payload_is(const uint8_t *img)
{
    return memcmp(g_dual_level_rec.payload, img + 12u, DUAL_HUD_PAYLOAD_LEN) == 0 &&
           g_dual_level_rec.tag == 0u;
}

static uint8_t img_tmp[DUAL_HUD_BIN_TOTAL_LEN];
static uint8_t img_sd[DUAL_HUD_BIN_TOTAL_LEN];
static uint8_t img_real[DUAL_HUD_BIN_TOTAL_LEN];
static int have_real;

int main(void)
{
    uint8_t bad[DUAL_HUD_BIN_TOTAL_LEN + 1u];
    FILE *f;
    size_t got;

    build_image(img_tmp, 1u);
    build_image(img_sd, 2u);

    /* T0: the real generator output, when present, is accepted as a /tmp_bt image. */
    f = fopen("build/dual_hud_payload.bin", "rb");
    if (f) {
        got = fread(img_real, 1u, sizeof(img_real), f);
        fclose(f);
        have_real = (got == sizeof(img_real));
    }
    if (have_real) {
        reset_mocks();
        memcpy(mock_tmp_img, img_real, sizeof(img_real));
        mock_tmp_len = sizeof(img_real);
        CHECK(dual_load_runtime_payload() == 1, "T0: real build/dual_hud_payload.bin must load from /tmp_bt");
        CHECK(payload_is(img_real), "T0: real payload bytes must be copied");
        CHECK(mock_sd_calls == 0u, "T0: SD must not be read when /tmp_bt is valid");
    } else {
        printf("note: build/dual_hud_payload.bin not found, T0 skipped\n");
    }

    /* T1: /tmp_bt valid and SD valid -> /tmp_bt wins, SD untouched. */
    reset_mocks();
    memcpy(mock_tmp_img, img_tmp, sizeof(img_tmp));
    mock_tmp_len = sizeof(img_tmp);
    memcpy(mock_sd_img, img_sd, sizeof(img_sd));
    mock_sd_len = sizeof(img_sd);
    CHECK(dual_load_runtime_payload() == 1, "T1: must load");
    CHECK(payload_is(img_tmp), "T1: /tmp_bt payload must win over SD");
    CHECK(mock_sd_calls == 0u, "T1: SD must not be read when /tmp_bt is valid");
    CHECK(strstr(mock_log, "SDK_DUAL_PAYLOAD=TMP") != NULL, "T1: log must say TMP");

    /* T2: /tmp_bt absent, SD valid -> SD payload. */
    reset_mocks();
    memcpy(mock_sd_img, img_sd, sizeof(img_sd));
    mock_sd_len = sizeof(img_sd);
    CHECK(dual_load_runtime_payload() == 1, "T2: must load from SD");
    CHECK(payload_is(img_sd), "T2: SD payload bytes must be copied");
    CHECK(mock_sd_calls == 1u, "T2: SD must be read exactly once");
    CHECK(strstr(mock_log, "SDK_DUAL_PAYLOAD=SD") != NULL, "T2: log must say SD");

    /* T3: /tmp_bt corrupt (checksum) -> falls back to SD. */
    reset_mocks();
    memcpy(mock_tmp_img, img_tmp, sizeof(img_tmp));
    mock_tmp_img[12u + 100u] ^= 0x5au;
    mock_tmp_len = sizeof(img_tmp);
    memcpy(mock_sd_img, img_sd, sizeof(img_sd));
    mock_sd_len = sizeof(img_sd);
    CHECK(dual_load_runtime_payload() == 1, "T3: bad /tmp_bt must fall back to SD");
    CHECK(payload_is(img_sd), "T3: payload must come from SD");

    /* T4: nothing anywhere -> no payload, histogram stays disabled. */
    reset_mocks();
    CHECK(dual_load_runtime_payload() == 0, "T4: no source must give no payload");
    CHECK(strstr(mock_log, "SDK_DUAL_PAYLOAD=NONE") != NULL, "T4: log must say NONE");

    /* T5..T8: bad SD images are all rejected. */
    memcpy(bad, img_sd, sizeof(img_sd));
    bad[0] ^= 0x01u; /* magic */
    reset_mocks();
    memcpy(mock_sd_img, bad, sizeof(img_sd));
    mock_sd_len = sizeof(img_sd);
    CHECK(dual_load_runtime_payload() == 0, "T5: bad magic must be rejected");

    memcpy(bad, img_sd, sizeof(img_sd));
    bad[12u + 5u] ^= 0x10u; /* payload byte, checksum now wrong */
    reset_mocks();
    memcpy(mock_sd_img, bad, sizeof(img_sd));
    mock_sd_len = sizeof(img_sd);
    CHECK(dual_load_runtime_payload() == 0, "T6: bad checksum must be rejected");

    memcpy(bad, img_sd, sizeof(img_sd));
    bad[DUAL_HUD_BIN_TOTAL_LEN] = 0xa5u; /* one trailing byte: card file is longer than the image */
    reset_mocks();
    memcpy(mock_sd_img, bad, DUAL_HUD_BIN_TOTAL_LEN + 1u);
    mock_sd_len = DUAL_HUD_BIN_TOTAL_LEN + 1u;
    CHECK(dual_load_runtime_payload() == 0, "T7: trailing byte on the SD file must be rejected");

    reset_mocks();
    memcpy(mock_sd_img, img_sd, sizeof(img_sd));
    mock_sd_len = DUAL_HUD_BIN_TOTAL_LEN - 1u; /* truncated */
    CHECK(dual_load_runtime_payload() == 0, "T8: truncated SD file must be rejected");

    /* T9: wrong length field, same file size -> rejected. */
    memcpy(bad, img_sd, sizeof(img_sd));
    put_le32(bad + 4u, DUAL_HUD_PAYLOAD_LEN - 1u);
    reset_mocks();
    memcpy(mock_sd_img, bad, sizeof(img_sd));
    mock_sd_len = sizeof(img_sd);
    CHECK(dual_load_runtime_payload() == 0, "T9: wrong length field must be rejected");

    /* T10: /tmp_bt with a trailing byte is rejected, SD then used. */
    reset_mocks();
    memcpy(mock_tmp_img, img_tmp, sizeof(img_tmp));
    mock_tmp_img[DUAL_HUD_BIN_TOTAL_LEN] = 0x00u;
    mock_tmp_len = DUAL_HUD_BIN_TOTAL_LEN + 1u;
    memcpy(mock_sd_img, img_sd, sizeof(img_sd));
    mock_sd_len = sizeof(img_sd);
    CHECK(dual_load_runtime_payload() == 1, "T10: must fall back to SD");
    CHECK(payload_is(img_sd), "T10: payload must come from SD");

    if (failures) {
        printf("%d check(s) failed\n", failures);
        return 1;
    }
    printf("dual payload host test: all checks passed\n");
    return 0;
}

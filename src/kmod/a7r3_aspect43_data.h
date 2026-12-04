/* Shared A7R3 v3.10 Pure-RAM 4:3 aspect ratio data (NO 1:1 support). */
#ifndef A7R3_ASPECT43_DATA_H
#define A7R3_ASPECT43_DATA_H

#include <stdint.h>

/* Verified A7R3 v3.10 av-cam.bin (base 0x635c6000) addresses */
#define A7R3_SA_ASPECT_VA         0x635dcb22u /* SA_PARAM_ASPECT_RATIO_SET_FIELD! */
#define A7R3_SA_ASPECT_LEN        8u
#define A7R3_SA_ASPECT_HW_VA      0x635dcb26u /* 28 d1 -> 28 d8 (bne -> bhi) */
#define A7R3_SA_ASPECT_HW_ORIG    0xd128u
#define A7R3_SA_ASPECT_HW_PATCH   0xd828u

#define A7R3_BASECROP_43_VA       0x646db320u /* 3 x { id, dims } = 24B */
#define A7R3_BASECROP_43_LEN      24u

#define A7R3_BACKUP_READ_VA       0x635e470cu /* RTOS BackupRead wrapper */
#define A7R3_BACKUP_READ_LEN      20u
#define A7R3_BACKUP_READ_GOT_PTR  0x6472de14u

#define A7R3_STILL_FMT_DIM_VA     0x645f8048u /* u16 w, u16 h */
#define A7R3_STILL_FMT_ASPECT_VA  0x645f8058u /* u32 aspect (0=16:9,1=4:3,2=3:2) */

#define A7R3_ASPECT43_BACKUP_COUNT 47u

static const unsigned char A7R3_SA_ASPECT_ORIG[A7R3_SA_ASPECT_LEN] = {
    0x12, 0xb1, 0x02, 0x2a, 0x28, 0xd1, 0x10, 0xe0
};

static const unsigned char A7R3_SA_ASPECT_PATCH[A7R3_SA_ASPECT_LEN] = {
    0x12, 0xb1, 0x02, 0x2a, 0x28, 0xd8, 0x10, 0xe0
};

static const unsigned char A7R3_BACKUP_READ_ORIG[A7R3_BACKUP_READ_LEN] = {
    0x08, 0xb5, 0x04, 0x4b, 0x04, 0x4a, 0x7b, 0x44, 0x9b, 0x58,
    0x5b, 0x69, 0xd3, 0xf8, 0x98, 0x32, 0x98, 0x47, 0x08, 0xbd
};

static const uint32_t A7R3_BASECROP_43_IDS[3] = {
    0x000502dcu, 0x000502d2u, 0x000502d7u
};

static const uint32_t A7R3_BASECROP_43_DIMS[3] = {
    0x14b81ba0u, /* 7072x5304 */
    0x0d7811f0u, /* 4592x3448 */
    0x0a600dd0u  /* 3536x2656 */
};

typedef struct {
    uint32_t id;
    uint32_t len;
    uint32_t lo;
    uint32_t hi;
} A7r3Aspect43BackupEntry;

/* All 47 verified 4:3 Backup entries from flash_backup_aspect_43_11.py (no 1:1 entries). */
static const A7r3Aspect43BackupEntry A7R3_ASPECT43_BACKUP_TABLE[A7R3_ASPECT43_BACKUP_COUNT] = {
    { 0x000502bdu, 8u, 0x14b81ba0u, 0x023c5b00u }, /* FF L 4:3 (7072x5304) */
    { 0x000502c2u, 8u, 0x0d7811f0u, 0x00f19880u }, /* FF M 4:3 (4592x3448) */
    { 0x000502c7u, 8u, 0x0a600dd0u, 0x008f4e00u }, /* FF S 4:3 (3536x2656) */
    { 0x00050290u, 8u, 0x0d7811f0u, 0x00f19880u }, /* APSC L 4:3 (4592x3448) */
    { 0x00050295u, 8u, 0x0a600dd0u, 0x008f4e00u }, /* APSC M 4:3 (3536x2656) */
    { 0x0005029au, 8u, 0x06c00900u, 0x003cc000u }, /* APSC S 4:3 (2304x1728) */
    { 0x000502dcu, 4u, 0x14b81ba0u, 0x00000000u }, /* Base L 4:3 (7072x5304) */
    { 0x000502d2u, 4u, 0x0d7811f0u, 0x00000000u }, /* Base M 4:3 (4592x3448) */
    { 0x000502d7u, 4u, 0x0a600dd0u, 0x00000000u }, /* Base S 4:3 (3536x2656) */
    { 0x000500a6u, 4u, 0x0000053fu, 0x00000000u }, /* BufKB FF 4:3 (1343) */
    { 0x000500a7u, 4u, 0x000003f4u, 0x00000000u }, /* BufKB APSC 4:3 (1012) */
    { 0x00050018u, 4u, 0x0000938bu, 0x00000000u }, /* Est L FF q0 4:3 */
    { 0x0005011au, 4u, 0x00003e5eu, 0x00000000u }, /* Est L APSC q0 4:3 */
    { 0x00050019u, 4u, 0x00005c44u, 0x00000000u }, /* Est L FF q1 4:3 */
    { 0x0005011bu, 4u, 0x000026fbu, 0x00000000u }, /* Est L APSC q1 4:3 */
    { 0x0005001au, 4u, 0x000048e0u, 0x00000000u }, /* Est L FF q2 4:3 */
    { 0x0005011cu, 4u, 0x00001f2fu, 0x00000000u }, /* Est L APSC q2 4:3 */
    { 0x0005001bu, 4u, 0x00002e22u, 0x00000000u }, /* Est L FF q3 4:3 */
    { 0x0005011du, 4u, 0x0000137du, 0x00000000u }, /* Est L APSC q3 4:3 */
    { 0x0005001cu, 4u, 0x0000302cu, 0x00000000u }, /* Est L FF q4 4:3 */
    { 0x0005011eu, 4u, 0x0000145au, 0x00000000u }, /* Est L APSC q4 4:3 */
    { 0x0005001du, 4u, 0x00001e1cu, 0x00000000u }, /* Est L FF q5 4:3 */
    { 0x0005011fu, 4u, 0x00000cb8u, 0x00000000u }, /* Est L APSC q5 4:3 */
    { 0x0005002au, 4u, 0x0000450du, 0x00000000u }, /* Est M FF q0 4:3 */
    { 0x00050138u, 4u, 0x00002901u, 0x00000000u }, /* Est M APSC q0 4:3 */
    { 0x0005002bu, 4u, 0x00002b28u, 0x00000000u }, /* Est M FF q1 4:3 */
    { 0x00050139u, 4u, 0x000019a1u, 0x00000000u }, /* Est M APSC q1 4:3 */
    { 0x0005002cu, 4u, 0x000023ceu, 0x00000000u }, /* Est M FF q2 4:3 */
    { 0x0005013au, 4u, 0x00001543u, 0x00000000u }, /* Est M APSC q2 4:3 */
    { 0x0005002du, 4u, 0x00001661u, 0x00000000u }, /* Est M FF q3 4:3 */
    { 0x0005013bu, 4u, 0x00000d4au, 0x00000000u }, /* Est M APSC q3 4:3 */
    { 0x0005002eu, 4u, 0x0000174cu, 0x00000000u }, /* Est M FF q4 4:3 */
    { 0x0005013cu, 4u, 0x00000dd5u, 0x00000000u }, /* Est M APSC q4 4:3 */
    { 0x0005002fu, 4u, 0x00000e8fu, 0x00000000u }, /* Est M FF q5 4:3 */
    { 0x0005013du, 4u, 0x000008a5u, 0x00000000u }, /* Est M APSC q5 4:3 */
    { 0x0005003cu, 4u, 0x00002decu, 0x00000000u }, /* Est S FF q0 4:3 */
    { 0x00050156u, 4u, 0x00001370u, 0x00000000u }, /* Est S APSC q0 4:3 */
    { 0x0005003du, 4u, 0x00001cb4u, 0x00000000u }, /* Est S FF q1 4:3 */
    { 0x00050157u, 4u, 0x00000c26u, 0x00000000u }, /* Est S APSC q1 4:3 */
    { 0x0005003eu, 4u, 0x0000186du, 0x00000000u }, /* Est S FF q2 4:3 */
    { 0x00050158u, 4u, 0x00000a57u, 0x00000000u }, /* Est S APSC q2 4:3 */
    { 0x0005003fu, 4u, 0x00000f44u, 0x00000000u }, /* Est S FF q3 4:3 */
    { 0x00050159u, 4u, 0x00000676u, 0x00000000u }, /* Est S APSC q3 4:3 */
    { 0x00050040u, 4u, 0x0000102cu, 0x00000000u }, /* Est S FF q4 4:3 */
    { 0x0005015au, 4u, 0x000006d8u, 0x00000000u }, /* Est S APSC q4 4:3 */
    { 0x00050041u, 4u, 0x00000a1bu, 0x00000000u }, /* Est S FF q5 4:3 */
    { 0x0005015bu, 4u, 0x00000447u, 0x00000000u }  /* Est S APSC q5 4:3 */
};

static inline int a7r3_aspect43_bytes_eq(const unsigned char *a,
                                         const unsigned char *b,
                                         unsigned int n)
{
    unsigned int i;
    for (i = 0u; i < n; i++)
        if (a[i] != b[i])
            return 0;
    return 1;
}

static inline void a7r3_aspect43_store_u32_le(unsigned char *dst, uint32_t v)
{
    dst[0] = (unsigned char)v;
    dst[1] = (unsigned char)(v >> 8);
    dst[2] = (unsigned char)(v >> 16);
    dst[3] = (unsigned char)(v >> 24);
}

static inline int a7r3_aspect43_lookup(uint32_t id, void *out_buf, unsigned int *out_len)
{
    unsigned int i;
    unsigned char *dst = (unsigned char *)out_buf;

    for (i = 0u; i < A7R3_ASPECT43_BACKUP_COUNT; i++) {
        const A7r3Aspect43BackupEntry *e = &A7R3_ASPECT43_BACKUP_TABLE[i];
        if (e->id == id) {
            if (dst) {
                a7r3_aspect43_store_u32_le(dst, e->lo);
                if (e->len == 8u)
                    a7r3_aspect43_store_u32_le(dst + 4u, e->hi);
            }
            if (out_len)
                *out_len = e->len;
            return 1;
        }
    }
    return 0;
}

static inline int a7r3_aspect43_lookup_u32(uint32_t id, uint32_t *out_val)
{
    unsigned int i;
    for (i = 0u; i < A7R3_ASPECT43_BACKUP_COUNT; i++) {
        if (A7R3_ASPECT43_BACKUP_TABLE[i].id == id) {
            if (out_val)
                *out_val = A7R3_ASPECT43_BACKUP_TABLE[i].lo;
            return 1;
        }
    }
    return 0;
}

#endif /* A7R3_ASPECT43_DATA_H */

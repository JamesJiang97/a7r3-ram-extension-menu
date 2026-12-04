#include "a7r3_native_tab7.h"
#include "a7r3_dual_hud.h"
#include "a7r3_input.h"
#include "a7r3_menu_touch.h"
#include "a7r3_pb_focus.h"
#include "a7r3_shutter_sfx.h"
#include "a7r3_sys.h"

/* Verified A7R3 v3.10 viewUnified2.so & libObj.so offsets */
#define VU2_MENU_ROOT_OFF         0x00a51c60UL
#define VU2_MLT_UPDATE_SLOT       0x008bcb7cUL /* PAS_MenuListTab vtable +0x1ac */
#define VU2_MLT_UPDATE_REAL       0x0056ef3dUL /* Thumb */
#define VU2_MLT_PLACE_WGT_REAL    0x0056d71bUL /* Thumb */
#define VU2_MLT_GET_ROW_CNT_REAL  0x0056d5c3UL /* Thumb: int(mlt*, int cat, int page) */
#define VU2_MLT_TAB_COUNT_OFF     0x1c8u
#define VU2_MLT_TAB_BG_OFF        0x960u
#define VU2_MLT_TAB6_ICON_OFF     0x1840u      /* 0xb80 + 6 * 0x220 */
#define VU2_MLT_TAB6_BAR_OFF      0x2720u      /* 0x1a60 + 6 * 0x220 */
#define GEN_ICON_SET_IMG_VT_IDX   (0x104u / 4u)
#define SONY_TAB_BG_6TAB          0x020cc146u

#define VU2_PROC_MGR_GUARD        0x00a48b0cUL
#define VU2_PROC_MGR_INST         0x00a48b10UL
#define VU2_PROC_MGR_VPTR         0x00867ae0UL
#define PROC_MGR_VT_COPY_WORDS    28u          /* -2 RTTI/offset words + 26 slots */
#define VU2_POPUP_OPEN_GOT        0x008cc46cUL
#define VU2_POPUP_OPEN_REAL       0x0053c8c5UL /* Thumb */
#define VU2_POPUP_OPEN_PLT0       0x00152c38UL /* viewUnified2.so .plt[0] lazy stub */
#define VU2_POPUP_OPEN_FLAG_OFF   0x15ad6u

#define LIBOBJ_TEXT_SETSTR_ID_GOT    0x0121aa9cUL
#define LIBOBJ_TEXT_SETSTR_ID_REAL   0x005dbe09UL /* Thumb */
#define LIBOBJ_TEXT_SETSTR_CSTR_REAL 0x005dbfa1UL /* Thumb */
#define LIBOBJ_ICON_SET_SCALING      0x003cfc4fUL /* Thumb: GEN_Icon::setScalingFlag(bool) */
#define LIBOBJ_ICON_SET_FILTER       0x003cfe91UL /* Thumb: GEN_Icon::setImageFilter(bool) */
#define LIBOBJ_RES_GET_IMG_SIZE      0x005c63e5UL /* Thumb: ResourceManager::getImageSize */

/* Verified A7R3 v3.10 CautionConfig.so offsets */
#define CC_ASPECT_VTABLE_GETSUB_SLOT  0x00905300UL /* _ZTV37CmnViewSettingNodeStlImageAspectRatio + 0xf8 (vt+0xf0) */
#define CC_GETSUB_REAL                0x00673997UL /* _ZN18CmnViewSettingNode10getSubNodeEPPPS_Ri (Thumb) */
#define CC_ASPECT_ROOT_OFF            0x00a5cac0UL /* cmnViewSettingNodeRootStlImageAspectRatio */
#define CC_ASPECT_ROOT_PROPS_OFF      0x00a101f0UL /* cmnViewSettingPropertiesStlImageAspectRatioRoot */
#define CC_ASPECT_3_2_PROPS_OFF       0x009d09c8UL /* cmnViewSettingPropertiesStlImageAspectRatioThree_Two */
#define CC_ASPECT_16_9_PROPS_OFF      0x00a39170UL /* cmnViewSettingPropertiesStlImageAspectRatioSixteen_Nine */
#define CC_ASPECT_4_3_PROPS_OFF       0x00a1fae8UL /* cmnViewSettingPropertiesStlImageAspectRatioFour_Three */
#define CC_ASPECT_1_1_PROPS_OFF       0x00a20ae0UL /* cmnViewSettingPropertiesStlImageAspectRatioOne_One */
#define ASPECT_PATCH_MAX              16u
#define CC_SIZE_VTABLE_GETSUB_SLOT    0x0093f198UL /* CmnViewSettingNodeStillImageSize vtable getSubNode slot */
#define CC_SIZE_ROOT_OFF              0x00a5b414UL /* cmnViewSettingNodeRootStillImageSize */
#define CC_SIZE_ROOT_PROPS_OFF        0x009d4cf0UL /* StillImageSize node properties (node->properties) */
#define CC_SIZE_SRC_L_OFF             0x00a23b78UL /* ..._L_38M: 4:3 Large 7072x5304 */
#define CC_SIZE_SRC_M_OFF             0x009eaa48UL /* ..._M_16M: 4:3 Medium 4592x3448 */
#define CC_SIZE_SRC_S_OFF             0x009bd910UL /* ..._S_9_4M: 4:3 Small 3536x2656 */
#define CC_SIZE_ORIG_COUNT            12
#define CC_SIZE_ADD_COUNT             3
#define SIZE_PATCH_MAX                16u

#define SONY_TAB7_BG_NORM            0x0205d9b5u
#define SONY_TAB7_FG_ICON            0x0205cb79u

/* Sony native string / icon IDs reused for ON/OFF option rows */
#define SONY_STR_ON               0x0204e109u
#define SONY_STR_OFF              0x0204e0d2u
#define SONY_ICON_ON              0x020ce47eu
#define SONY_ICON_OFF             0x020ce47cu
#define SONY_STAT_ON              0x020ce47du
#define SONY_STAT_OFF             0x020ce491u

/* Custom virtual proc_ids (far above Sony's 0x259 range) */
#define PROC_ID_EXT_BASE          0x7f01
#define PROC_ID_EXT_EV_SHIELD     0x7f01
#define PROC_ID_EXT_DUAL_HUD      0x7f02
#define PROC_ID_EXT_PB_FOCUS      0x7f03
#define PROC_ID_EXT_SFX_ENABLE    0x7f04
#define PROC_ID_EXT_SFX_VOL       0x7f05
#define PROC_ID_EXT_SFX_PREVIEW   0x7f06
#define PROC_ID_EXT_SFX_SELECT    0x7f07
#define PROC_ID_EXT_SFX_RESCAN    0x7f08
#define PROC_ID_EXT_RESET_ALL     0x7f09
#define PROC_ID_EXT_MENU_TOUCH    0x7f0a
#define PROC_ID_EXT_MAX           0x7f0a

/* Custom synthetic string resource IDs */
#define STR_SYN_BASE              0x7f010000u
#define STR_SYN_TAB_TITLE         0x7f010001u
#define STR_SYN_EV_SHIELD_T       0x7f010002u
#define STR_SYN_EV_SHIELD_G       0x7f010003u
#define STR_SYN_DUAL_HUD_T        0x7f010004u
#define STR_SYN_DUAL_HUD_G        0x7f010005u
#define STR_SYN_PB_FOCUS_T        0x7f010006u
#define STR_SYN_PB_FOCUS_G        0x7f010007u
#define STR_SYN_SFX_EN_T          0x7f010008u
#define STR_SYN_SFX_EN_G          0x7f010009u
#define STR_SYN_SFX_VOL_T         0x7f01000au
#define STR_SYN_SFX_VOL_G         0x7f01000bu
#define STR_SYN_SFX_PREV_T        0x7f01000cu
#define STR_SYN_SFX_PREV_G        0x7f01000du
#define STR_SYN_SFX_SEL_T         0x7f01000eu
#define STR_SYN_SFX_SEL_G         0x7f01000fu
#define STR_SYN_SFX_SCAN_T        0x7f010010u
#define STR_SYN_SFX_SCAN_G        0x7f010011u
#define STR_SYN_RESET_T           0x7f010012u
#define STR_SYN_RESET_G           0x7f010013u
#define STR_SYN_VOL_LOW           0x7f010014u
#define STR_SYN_VOL_MID           0x7f010015u
#define STR_SYN_VOL_HIGH          0x7f010016u
#define STR_SYN_TOUCH_T           0x7f010017u
#define STR_SYN_TOUCH_G           0x7f010018u
#define STR_SYN_SFX_MODE_OFF      0x7f010019u
#define STR_SYN_SFX_MODE_MECH     0x7f01001au
#define STR_SYN_SFX_MODE_ESHUT    0x7f01001bu
#define STR_SYN_SFX_MODE_BOTH     0x7f01001cu
#define STR_SYN_SFX_SCAN_DONE     0x7f01001du
#define STR_SYN_SFX_SCAN_OK       0x7f01001eu
#define STR_SYN_SFX_ITEM_BASE     0x7f010080u

/* Exact 40-byte A7R3 CmnViewSettingNode layout */
struct cmn_setting_prop_rec {
    int32_t key;
    int32_t kind;
    uint32_t value;
};

struct cmn_setting_props {
    const struct cmn_setting_prop_rec *recs;
    int count;
};

struct cmn_setting_node {
    unsigned vptr;
    void **children;
    int count;
    const struct cmn_setting_props *properties;
    void *parent;
    int depth;
    int selected;
    int selectable;
    int physical;
    unsigned state;
};

typedef int  (*mlt_update_fn)(void *self);
typedef void (*mlt_place_wgt_fn)(void *self, void *widget, const int16_t rect[4], int visible);
typedef int  (*mlt_get_row_cnt_fn)(void *self, int cat, int page);
typedef void (*gen_icon_set_img_fn)(void *icon, unsigned res_id, int flag);
typedef void (*gen_icon_set_bool_fn)(void *icon, int flag);
typedef void (*res_get_img_size_fn)(unsigned res_id, uint16_t *out_w, uint16_t *out_h);
typedef void (*text_setstr_id_fn)(void *sprite, unsigned res_id);
typedef void (*text_setstr_cstr_fn)(void *sprite, const char *utf8);
typedef int  (*popup_open_fn)(void *popup, void *open_info, void *node);

typedef int (*mgr_get_value_fn)(void *mgr, int proc_id, int *out_val);
typedef int (*mgr_set_value_fn)(void *mgr, int proc_id, int val);
typedef int (*mgr_query_fn)(void *mgr, int proc_id);
typedef int (*mgr_query_val_fn)(void *mgr, int proc_id, int val);
typedef int (*mgr_exec_fn)(void *mgr, int proc_id);
typedef int (*aspect_getsub_fn)(struct cmn_setting_node *self,
                                void ***out_children, int *out_count);

/* Hook state */
static int g_tab7_installed;
static unsigned long g_vu2_base;
static unsigned long g_obj_base;

static struct cmn_setting_node *g_root_node;
static void **g_orig_root_children;
static int g_orig_root_count;
static void *g_root_children7[7];

struct aspect_patch_slot {
    struct cmn_setting_node *node;
    void **orig_children;
    int orig_count;
    void *children4[4];
    struct cmn_setting_node node43;
    struct cmn_setting_node node11;
};

static unsigned long g_cc_base;
static volatile unsigned long *g_aspect_getsub_slot;
static unsigned long g_orig_aspect_getsub;
static aspect_getsub_fn g_real_aspect_getsub;
static volatile unsigned g_aspect_lock;
static struct aspect_patch_slot g_aspect_slots[ASPECT_PATCH_MAX];
static unsigned g_aspect_slot_cnt;

static void aspect43_11_upgrade_node(struct cmn_setting_node *node);

static volatile unsigned long *g_mlt_update_slot;
static unsigned long g_orig_mlt_update;
static mlt_update_fn g_real_mlt_update;
static mlt_place_wgt_fn g_mlt_place_wgt;
static mlt_get_row_cnt_fn g_mlt_get_row_cnt;
static gen_icon_set_bool_fn g_icon_set_scaling;
static gen_icon_set_bool_fn g_icon_set_filter;
static uint16_t g_tab7_fg_w;
static uint16_t g_tab7_fg_h;

static unsigned long g_mgr_vt_raw[PROC_MGR_VT_COPY_WORDS];
static volatile unsigned long *g_mgr_vptr_slot;
static unsigned long g_orig_mgr_vptr;
static mgr_get_value_fn g_real_get_value;
static mgr_set_value_fn g_real_set_value;
static mgr_query_fn     g_real_is_grayout;
static mgr_query_val_fn g_real_is_grayout_val;
static mgr_query_fn     g_real_is_disable;
static mgr_query_val_fn g_real_is_disable_val;
static mgr_exec_fn      g_real_exec;

static volatile unsigned long *g_text_setstr_got;
static unsigned long g_orig_text_setstr_got;
static text_setstr_id_fn g_real_text_setstr_id;
static text_setstr_cstr_fn g_real_text_setstr_cstr;

static volatile unsigned long *g_popup_open_got;
static unsigned long g_orig_popup_open_got;
static popup_open_fn g_real_popup_open;
static void *volatile g_last_mlt;
static volatile int g_scan_popup_opening;
static char g_scan_popup_msg[64];
static char g_scan_row_msg[32];

static volatile unsigned g_mlt_hits;
static volatile unsigned g_mgr_hits;
static volatile unsigned g_text_hits;
static unsigned g_last_mlt_hits;
static unsigned g_last_mgr_hits;
static unsigned g_last_text_hits;

/* =========================================================================
 * Custom CmnViewSettingNode Tree for Tab 6 (2 Pages, 9 Native Setting Items)
 * ========================================================================= */

static const struct cmn_setting_prop_rec g_tab7_recs[] = {
    { 0x00, 0, 0xffffffffu },
    { 0x02, 0, SONY_TAB7_FG_ICON }, /* Foreground white icon overlay (paired with 0x0205d9b5/b7/b4) */
    { 0x06, 0, 0xffffffffu },
    { 0x13, 1, 2u },                /* Tab theme group */
    { 0x1d, 0, SONY_TAB7_BG_NORM }, /* Sony unused 7th tab background normal */
    { 0x1e, 0, 0x0205d9b7u },       /* Sony unused 7th tab background active */
    { 0x1f, 0, 0x0205d9b4u },       /* Sony unused 7th tab background highlight */
};
static const struct cmn_setting_props g_tab7_props = { g_tab7_recs, 7 };

static const struct cmn_setting_prop_rec g_page1_recs[] = {
    { 0x00, 0, STR_SYN_TAB_TITLE },
    { 0x06, 0, STR_SYN_TAB_TITLE },
    { 0x0b, 1, 1u },
};
static const struct cmn_setting_props g_page1_props = { g_page1_recs, 3 };

static const struct cmn_setting_prop_rec g_page2_recs[] = {
    { 0x00, 0, STR_SYN_TAB_TITLE },
    { 0x06, 0, STR_SYN_TAB_TITLE },
    { 0x0b, 1, 2u },
};
static const struct cmn_setting_props g_page2_props = { g_page2_recs, 3 };

#define DECL_TOGGLE_ITEM(TAG, STR_T, STR_G, PROC_ID) \
    static const struct cmn_setting_prop_rec TAG##_recs[] = { \
        { 0x00, 0, (STR_T) }, \
        { 0x06, 0, (STR_G) }, \
        { 0x0b, 1, 2u }, \
        { 0x0c, 1, 0u }, /* style 0: level-2 option list popup */ \
        { 0x0e, 1, (uint32_t)(PROC_ID) }, \
        { 0x20, 1, 0u }, \
    }; \
    static const struct cmn_setting_props TAG##_props = { TAG##_recs, 6 };

#define DECL_EXEC_ITEM(TAG, STR_T, STR_G, PROC_ID) \
    static const struct cmn_setting_prop_rec TAG##_recs[] = { \
        { 0x00, 0, (STR_T) }, \
        { 0x06, 0, (STR_G) }, \
        { 0x0b, 1, 2u }, \
        { 0x0c, 1, 4u }, /* style 4: direct action item */ \
        { 0x0e, 1, (uint32_t)(PROC_ID) }, \
        { 0x20, 1, 0u }, \
    }; \
    static const struct cmn_setting_props TAG##_props = { TAG##_recs, 6 };

DECL_TOGGLE_ITEM(g_p1_ev,   STR_SYN_EV_SHIELD_T, STR_SYN_EV_SHIELD_G, PROC_ID_EXT_EV_SHIELD)
DECL_TOGGLE_ITEM(g_p1_dual, STR_SYN_DUAL_HUD_T,  STR_SYN_DUAL_HUD_G,  PROC_ID_EXT_DUAL_HUD)
DECL_TOGGLE_ITEM(g_p1_pb,   STR_SYN_PB_FOCUS_T,  STR_SYN_PB_FOCUS_G,  PROC_ID_EXT_PB_FOCUS)
DECL_TOGGLE_ITEM(g_p1_tch,  STR_SYN_TOUCH_T,     STR_SYN_TOUCH_G,     PROC_ID_EXT_MENU_TOUCH)
DECL_TOGGLE_ITEM(g_p1_sfx,  STR_SYN_SFX_EN_T,    STR_SYN_SFX_EN_G,    PROC_ID_EXT_SFX_ENABLE)
DECL_TOGGLE_ITEM(g_p1_vol,  STR_SYN_SFX_VOL_T,   STR_SYN_SFX_VOL_G,   PROC_ID_EXT_SFX_VOL)

DECL_TOGGLE_ITEM(g_p2_sel,  STR_SYN_SFX_SEL_T,   STR_SYN_SFX_SEL_G,   PROC_ID_EXT_SFX_SELECT)
DECL_EXEC_ITEM  (g_p2_prv,  STR_SYN_SFX_PREV_T,  STR_SYN_SFX_PREV_G,  PROC_ID_EXT_SFX_PREVIEW)
DECL_TOGGLE_ITEM(g_p2_scan, STR_SYN_SFX_SCAN_T,  STR_SYN_SFX_SCAN_G,  PROC_ID_EXT_SFX_RESCAN)
DECL_EXEC_ITEM  (g_p2_rst,  STR_SYN_RESET_T,     STR_SYN_RESET_G,     PROC_ID_EXT_RESET_ALL)

#define DECL_OPT_REC(TAG, STR_T, STR_G, ICON, STAT, VAL) \
    static const struct cmn_setting_prop_rec TAG##_recs[] = { \
        { 0x00, 0, (STR_T) }, \
        { 0x01, 0, (ICON) }, \
        { 0x05, 0, (STAT) }, \
        { 0x06, 0, (STR_G) }, \
        { 0x0b, 1, 0u }, \
        { 0x0c, 1, 1u }, \
        { 0x0f, 1, (uint32_t)(VAL) }, \
        { 0x10, 1, (uint32_t)(VAL) }, \
    }; \
    static const struct cmn_setting_props TAG##_props = { TAG##_recs, 8 };

/* Shared ON/OFF option children for binary toggles */
DECL_OPT_REC(g_opt_on_ev,   SONY_STR_ON,  STR_SYN_EV_SHIELD_G, SONY_ICON_ON,  SONY_STAT_ON,  0u)
DECL_OPT_REC(g_opt_off_ev,  SONY_STR_OFF, STR_SYN_EV_SHIELD_G, SONY_ICON_OFF, SONY_STAT_OFF, 1u)
DECL_OPT_REC(g_opt_on_dh,   SONY_STR_ON,  STR_SYN_DUAL_HUD_G,  SONY_ICON_ON,  SONY_STAT_ON,  0u)
DECL_OPT_REC(g_opt_off_dh,  SONY_STR_OFF, STR_SYN_DUAL_HUD_G,  SONY_ICON_OFF, SONY_STAT_OFF, 1u)
DECL_OPT_REC(g_opt_on_pb,   SONY_STR_ON,  STR_SYN_PB_FOCUS_G,  SONY_ICON_ON,  SONY_STAT_ON,  0u)
DECL_OPT_REC(g_opt_off_pb,  SONY_STR_OFF, STR_SYN_PB_FOCUS_G,  SONY_ICON_OFF, SONY_STAT_OFF, 1u)
DECL_OPT_REC(g_opt_on_tch,  SONY_STR_ON,  STR_SYN_TOUCH_G,     SONY_ICON_ON,  SONY_STAT_ON,  0u)
DECL_OPT_REC(g_opt_off_tch, SONY_STR_OFF, STR_SYN_TOUCH_G,     SONY_ICON_OFF, SONY_STAT_OFF, 1u)

/* Shutter SFX mode options (0=Off, 1=Mech, 2=EShut, 3=Both) */
DECL_OPT_REC(g_opt_sfx_m0, STR_SYN_SFX_MODE_OFF,   STR_SYN_SFX_EN_G, 0u, 0u, A7R3_SFX_MODE_OFF)
DECL_OPT_REC(g_opt_sfx_m1, STR_SYN_SFX_MODE_MECH,  STR_SYN_SFX_EN_G, 0u, 0u, A7R3_SFX_MODE_MECH)
DECL_OPT_REC(g_opt_sfx_m2, STR_SYN_SFX_MODE_ESHUT, STR_SYN_SFX_EN_G, 0u, 0u, A7R3_SFX_MODE_ESHUT)
DECL_OPT_REC(g_opt_sfx_m3, STR_SYN_SFX_MODE_BOTH,  STR_SYN_SFX_EN_G, 0u, 0u, A7R3_SFX_MODE_BOTH)

/* SD scan completion options (2 children required for ViewSettingMenu Level-2 popup) */
DECL_OPT_REC(g_opt_scan_done, STR_SYN_SFX_SCAN_DONE, STR_SYN_SFX_SCAN_G, 0u, 0u, 0u)
DECL_OPT_REC(g_opt_scan_ok,   STR_SYN_SFX_SCAN_OK,   STR_SYN_SFX_SCAN_G, 0u, 0u, 1u)

/* Volume options (0=Low, 1=Mid, 2=High) */
DECL_OPT_REC(g_opt_vol0, STR_SYN_VOL_LOW,  STR_SYN_SFX_VOL_G, 0u, 0u, 0u)
DECL_OPT_REC(g_opt_vol1, STR_SYN_VOL_MID,  STR_SYN_SFX_VOL_G, 0u, 0u, 1u)
DECL_OPT_REC(g_opt_vol2, STR_SYN_VOL_HIGH, STR_SYN_SFX_VOL_G, 0u, 0u, 2u)

/* Sound track dynamic option table (0..16) */
static struct cmn_setting_prop_rec g_sfx_opt_recs[A7R3_SFX_MAX_TOTAL][8];
static struct cmn_setting_props g_sfx_opt_props[A7R3_SFX_MAX_TOTAL];
static struct cmn_setting_node g_sfx_opt_nodes[A7R3_SFX_MAX_TOTAL];
static void *g_sfx_opt_ptrs[A7R3_SFX_MAX_TOTAL];

static struct cmn_setting_node g_opt_nodes_onoff[8];
static void *g_ev_opt_ptrs[2]    = { &g_opt_nodes_onoff[0], &g_opt_nodes_onoff[1] };
static void *g_dh_opt_ptrs[2]    = { &g_opt_nodes_onoff[2], &g_opt_nodes_onoff[3] };
static void *g_pb_opt_ptrs[2]    = { &g_opt_nodes_onoff[4], &g_opt_nodes_onoff[5] };
static void *g_tch_opt_ptrs[2]   = { &g_opt_nodes_onoff[6], &g_opt_nodes_onoff[7] };

static struct cmn_setting_node g_sfx_mode_nodes[4];
static void *g_sfx_mode_ptrs[4]  = {
    &g_sfx_mode_nodes[0], &g_sfx_mode_nodes[1],
    &g_sfx_mode_nodes[2], &g_sfx_mode_nodes[3]
};

static struct cmn_setting_node g_scan_opt_nodes[2];
static void *g_scan_opt_ptrs[2] = { &g_scan_opt_nodes[0], &g_scan_opt_nodes[1] };

static struct cmn_setting_node g_vol_nodes[3];
static void *g_vol_ptrs[3] = { &g_vol_nodes[0], &g_vol_nodes[1], &g_vol_nodes[2] };

static struct cmn_setting_node g_p1_nodes[6];
static void *g_p1_ptrs[6] = {
    &g_p1_nodes[0], &g_p1_nodes[1], &g_p1_nodes[2],
    &g_p1_nodes[3], &g_p1_nodes[4], &g_p1_nodes[5]
};

static struct cmn_setting_node g_p2_nodes[4];
static void *g_p2_ptrs[4] = {
    &g_p2_nodes[0], &g_p2_nodes[1], &g_p2_nodes[2], &g_p2_nodes[3]
};

static struct cmn_setting_node g_page_nodes[2];
static void *g_tab7_page_ptrs[2] = { &g_page_nodes[0], &g_page_nodes[1] };

static struct cmn_setting_node g_tab7_node;

static void zero_node(struct cmn_setting_node *n, unsigned vptr,
                      void **children, int count,
                      const struct cmn_setting_props *props)
{
    n->vptr = vptr;
    n->children = children;
    n->count = count;
    n->properties = props;
    n->parent = NULL;
    n->depth = 0;
    n->selected = -1;
    n->selectable = 1;
    n->physical = -1;
    n->state = 0u;
}

static void build_native_tree_nodes(unsigned node_vptr)
{
    unsigned i;
    static const struct cmn_setting_props *const onoff_props[8] = {
        &g_opt_on_ev_props,  &g_opt_off_ev_props,
        &g_opt_on_dh_props,  &g_opt_off_dh_props,
        &g_opt_on_pb_props,  &g_opt_off_pb_props,
        &g_opt_on_tch_props, &g_opt_off_tch_props,
    };

    for (i = 0u; i < 8u; i++)
        zero_node(&g_opt_nodes_onoff[i], node_vptr, NULL, 0, onoff_props[i]);

    zero_node(&g_sfx_mode_nodes[0], node_vptr, NULL, 0, &g_opt_sfx_m0_props);
    zero_node(&g_sfx_mode_nodes[1], node_vptr, NULL, 0, &g_opt_sfx_m1_props);
    zero_node(&g_sfx_mode_nodes[2], node_vptr, NULL, 0, &g_opt_sfx_m2_props);
    zero_node(&g_sfx_mode_nodes[3], node_vptr, NULL, 0, &g_opt_sfx_m3_props);
    zero_node(&g_scan_opt_nodes[0], node_vptr, NULL, 0, &g_opt_scan_done_props);
    zero_node(&g_scan_opt_nodes[1], node_vptr, NULL, 0, &g_opt_scan_ok_props);

    zero_node(&g_vol_nodes[0], node_vptr, NULL, 0, &g_opt_vol0_props);
    zero_node(&g_vol_nodes[1], node_vptr, NULL, 0, &g_opt_vol1_props);
    zero_node(&g_vol_nodes[2], node_vptr, NULL, 0, &g_opt_vol2_props);

    for (i = 0u; i < A7R3_SFX_MAX_TOTAL; i++) {
        uint32_t sid = STR_SYN_SFX_ITEM_BASE + i;
        g_sfx_opt_recs[i][0] = (struct cmn_setting_prop_rec){ 0x00, 0, sid };
        g_sfx_opt_recs[i][1] = (struct cmn_setting_prop_rec){ 0x01, 0, 0u };
        g_sfx_opt_recs[i][2] = (struct cmn_setting_prop_rec){ 0x05, 0, 0u };
        g_sfx_opt_recs[i][3] = (struct cmn_setting_prop_rec){ 0x06, 0, STR_SYN_SFX_SEL_G };
        g_sfx_opt_recs[i][4] = (struct cmn_setting_prop_rec){ 0x0b, 1, 0u };
        g_sfx_opt_recs[i][5] = (struct cmn_setting_prop_rec){ 0x0c, 1, 1u };
        g_sfx_opt_recs[i][6] = (struct cmn_setting_prop_rec){ 0x0f, 1, i };
        g_sfx_opt_recs[i][7] = (struct cmn_setting_prop_rec){ 0x10, 1, i };
        g_sfx_opt_props[i].recs = g_sfx_opt_recs[i];
        g_sfx_opt_props[i].count = 8;
        zero_node(&g_sfx_opt_nodes[i], node_vptr, NULL, 0, &g_sfx_opt_props[i]);
        g_sfx_opt_ptrs[i] = &g_sfx_opt_nodes[i];
    }

    zero_node(&g_p1_nodes[0], node_vptr, g_ev_opt_ptrs,   2, &g_p1_ev_props);
    zero_node(&g_p1_nodes[1], node_vptr, g_dh_opt_ptrs,   2, &g_p1_dual_props);
    zero_node(&g_p1_nodes[2], node_vptr, g_pb_opt_ptrs,   2, &g_p1_pb_props);
    zero_node(&g_p1_nodes[3], node_vptr, g_tch_opt_ptrs,  2, &g_p1_tch_props);
    zero_node(&g_p1_nodes[4], node_vptr, g_sfx_mode_ptrs, 4, &g_p1_sfx_props);
    zero_node(&g_p1_nodes[5], node_vptr, g_vol_ptrs,      3, &g_p1_vol_props);

    zero_node(&g_p2_nodes[0], node_vptr, g_sfx_opt_ptrs, A7R3_SFX_MAX_TOTAL, &g_p2_sel_props);
    zero_node(&g_p2_nodes[1], node_vptr, NULL,           0,                  &g_p2_prv_props);
    zero_node(&g_p2_nodes[2], node_vptr, g_scan_opt_ptrs, 2,                 &g_p2_scan_props);
    zero_node(&g_p2_nodes[3], node_vptr, NULL,           0,                  &g_p2_rst_props);

    zero_node(&g_page_nodes[0], node_vptr, g_p1_ptrs, 6, &g_page1_props);
    zero_node(&g_page_nodes[1], node_vptr, g_p2_ptrs, 4, &g_page2_props);

    zero_node(&g_tab7_node, node_vptr, g_tab7_page_ptrs, 2, &g_tab7_props);
}

/* =========================================================================
 * Hook 1: TextSprite::SetString(res_id) -> resolve synthetic UTF-8 strings
 * ========================================================================= */

static unsigned append_cstr(char *dst, unsigned pos, unsigned cap, const char *s)
{
    while (*s && pos + 1u < cap)
        dst[pos++] = *s++;
    dst[pos] = '\0';
    return pos;
}

static unsigned append_uint(char *dst, unsigned pos, unsigned cap, unsigned val)
{
    static const unsigned p10[10] = {
        1000000000u, 100000000u, 10000000u, 1000000u, 100000u,
        10000u, 1000u, 100u, 10u, 1u
    };
    int started = 0;
    unsigned i;
    for (i = 0u; i < 10u; i++) {
        unsigned base = p10[i];
        unsigned d = 0u;
        while (val >= base) {
            val -= base;
            d++;
        }
        if (d > 0u || started || i == 9u) {
            started = 1;
            if (pos + 1u < cap)
                dst[pos++] = (char)('0' + d);
        }
    }
    dst[pos] = '\0';
    return pos;
}

static void format_scan_strings(int cnt)
{
    unsigned ucnt = (cnt < 0) ? 0u : (unsigned)cnt;
    unsigned pos;

    pos = append_uint(g_scan_row_msg, 0u, (unsigned)sizeof(g_scan_row_msg), ucnt);
    append_cstr(g_scan_row_msg, pos, (unsigned)sizeof(g_scan_row_msg), " 个音效");

    if (cnt > 0) {
        pos = append_cstr(g_scan_popup_msg, 0u, (unsigned)sizeof(g_scan_popup_msg), "刷新成功！找到 ");
        pos = append_uint(g_scan_popup_msg, pos, (unsigned)sizeof(g_scan_popup_msg), ucnt);
        append_cstr(g_scan_popup_msg, pos, (unsigned)sizeof(g_scan_popup_msg), " 个音效");
    } else {
        append_cstr(g_scan_popup_msg, 0u, (unsigned)sizeof(g_scan_popup_msg), "刷新成功（未找到WAV）");
    }
}

static const char *lookup_synthetic_utf8(unsigned res_id)
{
    if (res_id >= STR_SYN_SFX_ITEM_BASE &&
        res_id < STR_SYN_SFX_ITEM_BASE + A7R3_SFX_MAX_TOTAL) {
        int idx = (int)(res_id - STR_SYN_SFX_ITEM_BASE);
        return a7r3_shutter_sfx_name(idx);
    }

    switch (res_id) {
    case STR_SYN_TAB_TITLE:   return "拓展菜单";
    case STR_SYN_EV_SHIELD_T: return "屏蔽曝光补偿波轮";
    case STR_SYN_EV_SHIELD_G: return "将物理曝光补偿拨盘输入始终固定为 0";
    case STR_SYN_DUAL_HUD_T:  return "水平仪与直方图同显";
    case STR_SYN_DUAL_HUD_G:
        return a7r3_dual_hud_has_payload()
            ? "在电子水平仪模式下同步显示实时直方图"
            : "未加载运行期双显载荷，当前为透传模式";
    case STR_SYN_PB_FOCUS_T:  return "相册显示焦点位置";
    case STR_SYN_PB_FOCUS_G:  return "回放照片时在画面上叠加标注对焦点位置";
    case STR_SYN_TOUCH_T:     return "菜单触摸控制";
    case STR_SYN_TOUCH_G:     return "开启后支持触摸原生菜单大类、翻页、列表、弹窗与白平衡";
    case STR_SYN_SFX_EN_T:    return "快门自定义音效";
    case STR_SYN_SFX_EN_G:    return "设置自定义快门音在机械快门或电子快门下的触发模式";
    case STR_SYN_SFX_MODE_OFF:   return "关闭";
    case STR_SYN_SFX_MODE_MECH:  return "机械快门启用";
    case STR_SYN_SFX_MODE_ESHUT: return "电子快门启用";
    case STR_SYN_SFX_MODE_BOTH:  return "均启用";
    case STR_SYN_SFX_VOL_T:   return "快门音效音量";
    case STR_SYN_SFX_VOL_G:   return "调节机身扬声器播放自定义快门音的音量";
    case STR_SYN_SFX_PREV_T:  return "试听当前快门音效";
    case STR_SYN_SFX_PREV_G:  return "立即通过机身扬声器试听当前选择的快门音效";
    case STR_SYN_SFX_SEL_T:   return "选择快门音效";
    case STR_SYN_SFX_SEL_G:   return "选择内置或内存卡 /SHUTTER_SFX/ 目录中的 WAV 音效";
    case STR_SYN_SFX_SCAN_T:  return "刷新SD卡音效列表";
    case STR_SYN_SFX_SCAN_G:  return "重新扫描卡1/卡2 /SHUTTER_SFX/ 下的 PCM WAV 文件";
    case STR_SYN_SFX_SCAN_DONE: {
        int in_popup = g_scan_popup_opening;
        if (!in_popup && g_last_mlt &&
            a7r3_pm_readable(g_last_mlt, VU2_POPUP_OPEN_FLAG_OFF + 4u) &&
            *((const uint8_t *)g_last_mlt + VU2_POPUP_OPEN_FLAG_OFF) == 1u) {
            in_popup = 1;
        }
        if (in_popup) {
            if (g_scan_popup_msg[0] == '\0')
                format_scan_strings(a7r3_shutter_sfx_sd_count());
            return g_scan_popup_msg;
        }
        format_scan_strings(a7r3_shutter_sfx_sd_count());
        return g_scan_row_msg;
    }
    case STR_SYN_SFX_SCAN_OK: return "确定";
    case STR_SYN_RESET_T:     return "恢复全部默认设置";
    case STR_SYN_RESET_G:     return "将拓展菜单所有增强开关与音效选项恢复为默认关闭";
    case STR_SYN_VOL_LOW:     return "低";
    case STR_SYN_VOL_MID:     return "中";
    case STR_SYN_VOL_HIGH:    return "高";
    default:                  return NULL;
    }
}

__attribute__((noinline))
static int tab7_popup_open_hook(void *popup, void *open_info, void *node)
{
    a7r3_log_hex("SDK_TAB7_POPUP_HIT=",
                 (unsigned long)(node == &g_p2_nodes[2] ? 2u : (node == &g_p2_nodes[0] ? 1u : 0u)));
    if (node == &g_p2_nodes[2]) {
        int cnt = a7r3_shutter_sfx_rescan_sd_sync();
        int rc;
        format_scan_strings(cnt);
        g_scan_popup_opening = 1;
        a7r3_dsb();
        rc = g_real_popup_open(popup, open_info, node);
        g_scan_popup_opening = 0;
        a7r3_dsb();
        return rc;
    }
    if (node == &g_p2_nodes[0] && a7r3_shutter_sfx_sd_count() == 0) {
        int cnt = a7r3_shutter_sfx_rescan_sd_sync();
        format_scan_strings(cnt);
    }
    if (node && g_cc_base) {
        struct cmn_setting_node *snode = (struct cmn_setting_node *)node;
        if (a7r3_pm_readable(snode, sizeof(*snode)) &&
            snode->count == 2 &&
            snode->properties == (const struct cmn_setting_props *)(g_cc_base + CC_ASPECT_ROOT_PROPS_OFF)) {
            aspect43_11_upgrade_node(snode);
        }
    }
    return g_real_popup_open(popup, open_info, node);
}

__attribute__((noinline))
static void tab7_text_setstr_hook(void *sprite, unsigned res_id)
{
    if (res_id >= STR_SYN_BASE && res_id <= 0x7f0100ffu && g_real_text_setstr_cstr) {
        const char *utf8 = lookup_synthetic_utf8(res_id);
        if (utf8) {
            g_text_hits++;
            g_real_text_setstr_cstr(sprite, utf8);
            return;
        }
    }
    g_real_text_setstr_id(sprite, res_id);
}

/* =========================================================================
 * Hook 2: PAS_MenuListTab layout update -> place reserved 7th tab widget
 * ========================================================================= */

__attribute__((noinline))
static int tab7_mlt_update_hook(void *self)
{
    int rc = g_real_mlt_update(self);
    if (self)
        g_last_mlt = self;
    if (self && g_mlt_place_wgt) {
        int tab_cnt = *(const int *)((const uint8_t *)self + VU2_MLT_TAB_COUNT_OFF);
        if (g_mlt_get_row_cnt) {
            int cur_cat = *(const int *)((const uint8_t *)self + 0x1d4u);
            int cur_page = *(const int *)((const uint8_t *)self + 0x1d8u);
            int row_cnt = g_mlt_get_row_cnt(self, cur_cat, cur_page);
            a7r3_menu_touch_notify_mlt(self, cur_cat, cur_page, row_cnt);
        }
        if (tab_cnt >= 7) {
            static const int16_t rect_tab6[4] = { 533, 0, 91, 66 };
            int16_t rect_bar6[4] = { 533, 0, 91, 66 };
            void *w_icon = (void *)((uint8_t *)self + VU2_MLT_TAB6_ICON_OFF);
            void *w_bar  = (void *)((uint8_t *)self + VU2_MLT_TAB6_BAR_OFF);
            void *w_bg   = (void *)((uint8_t *)self + VU2_MLT_TAB_BG_OFF);

            if (g_icon_set_scaling)
                g_icon_set_scaling(w_icon, 1);
            if (g_icon_set_filter)
                g_icon_set_filter(w_icon, 1);
            g_mlt_place_wgt(self, w_icon, rect_tab6, 1);

            if (g_tab7_fg_w > 0u && g_tab7_fg_w <= 160u &&
                g_tab7_fg_h > 0u && g_tab7_fg_h <= 100u) {
                rect_bar6[0] = (int16_t)(533 + ((91 - (int)g_tab7_fg_w) / 2));
                rect_bar6[1] = (int16_t)((66 - (int)g_tab7_fg_h) / 2);
                rect_bar6[2] = (int16_t)g_tab7_fg_w;
                rect_bar6[3] = (int16_t)g_tab7_fg_h;
            }
            if (g_icon_set_scaling)
                g_icon_set_scaling(w_bar, 0);
            g_mlt_place_wgt(self, w_bar, rect_bar6, 1);

            if (a7r3_pm_readable(w_bg, 4u)) {
                const unsigned long *vt = (const unsigned long *)(uintptr_t)(*(const unsigned long *)w_bg);
                if (vt && a7r3_pm_readable(vt, (GEN_ICON_SET_IMG_VT_IDX + 1u) * 4u)) {
                    gen_icon_set_img_fn set_img = (gen_icon_set_img_fn)vt[GEN_ICON_SET_IMG_VT_IDX];
                    if (set_img)
                        set_img(w_bg, SONY_TAB_BG_6TAB, 0);
                }
            }
            g_mlt_hits++;
        }
    }
    return rc;
}

/* =========================================================================
 * Hook 3: CmnViewProcessDataMgr vtable -> pure-RAM get/set/disable/exec
 * ========================================================================= */

static int is_ext_proc(int proc_id)
{
    return proc_id >= PROC_ID_EXT_BASE && proc_id <= PROC_ID_EXT_MAX;
}

static int size43_aspect_value(void *mgr);

/* JPEG-size class (0=L,1=M,2=S) of a proc-0 value id, -1 if not a still-image size we track. */
static int size43_class_of(int val)
{
    switch (val) {
    case 0x56: case 0x5b: case 0x5c:             return 0;
    case 0x57: case 0x58: case 0x5d:             return 1;
    case 0x59: case 0x5a: case 0x5e: case 0x5f:  return 2;
    default:                                      return -1;
    }
}

static const int g_size43_vals[3] = { 0x5b, 0x5d, 0x5e };
static int g_size43_class;

__attribute__((noinline))
static int mgr_get_value_hook(void *mgr, int proc_id, int *out_val)
{
    if (is_ext_proc(proc_id)) {
        g_mgr_hits++;
        if (!out_val)
            return 0;
        switch (proc_id) {
        case PROC_ID_EXT_EV_SHIELD:
            *out_val = a7r3_input_get_ev_dial_shield() ? 0 : 1;
            return 1;
        case PROC_ID_EXT_DUAL_HUD:
            *out_val = a7r3_dual_hud_get_enabled() ? 0 : 1;
            return 1;
        case PROC_ID_EXT_PB_FOCUS:
            *out_val = a7r3_pb_focus_get_enabled() ? 0 : 1;
            return 1;
        case PROC_ID_EXT_MENU_TOUCH:
            *out_val = a7r3_menu_touch_get_enabled() ? 0 : 1;
            return 1;
        case PROC_ID_EXT_SFX_ENABLE:
            *out_val = a7r3_shutter_sfx_get_mode();
            return 1;
        case PROC_ID_EXT_SFX_VOL:
            *out_val = a7r3_shutter_sfx_get_volume();
            return 1;
        case PROC_ID_EXT_SFX_SELECT:
            *out_val = a7r3_shutter_sfx_get_selected();
            return 1;
        case PROC_ID_EXT_SFX_RESCAN:
            *out_val = 0;
            return 1;
        default:
            *out_val = 0;
            return 1;
        }
    }
    {
        int r = g_real_get_value(mgr, proc_id, out_val);
        if (proc_id == 0 && out_val) {
            static int last = -1;
            int cur = *out_val;
            if (r) {
                int c = size43_class_of(cur);
                if (c >= 0)
                    g_size43_class = c;
            } else if (size43_aspect_value(mgr) == 2) {
                /* The firmware value table (model 0xd) has no 4:3 row, so its getValue fails even though the
                 * size class was stored; report the 4:3 value of the stored class instead. */
                cur = g_size43_vals[g_size43_class];
                *out_val = cur;
                r = 1;
            }
            if (cur != last) {
                last = cur;
                a7r3_log_hex("SDK_SZGET=", ((unsigned long)((unsigned)cur & 0xffffu) << 8) | ((unsigned)r & 0xffu));
            }
        }
        return r;
    }
}

__attribute__((noinline))
static int mgr_set_value_hook(void *mgr, int proc_id, int val)
{
    if (is_ext_proc(proc_id)) {
        g_mgr_hits++;
        a7r3_log_hex("SDK_TAB7_SET=", ((unsigned long)(unsigned)proc_id << 16) | ((unsigned)val & 0xffffu));
        switch (proc_id) {
        case PROC_ID_EXT_EV_SHIELD:
            a7r3_input_set_ev_dial_shield(val == 0 ? 1 : 0);
            return 1;
        case PROC_ID_EXT_DUAL_HUD:
            a7r3_dual_hud_set_enabled(val == 0 ? 1 : 0);
            return 1;
        case PROC_ID_EXT_PB_FOCUS:
            a7r3_pb_focus_set_enabled(val == 0 ? 1 : 0);
            return 1;
        case PROC_ID_EXT_MENU_TOUCH:
            a7r3_menu_touch_set_enabled(val == 0 ? 1 : 0);
            return 1;
        case PROC_ID_EXT_SFX_ENABLE:
            a7r3_shutter_sfx_set_mode(val);
            return 1;
        case PROC_ID_EXT_SFX_VOL:
            a7r3_shutter_sfx_set_volume(val);
            return 1;
        case PROC_ID_EXT_SFX_SELECT:
            if (val >= a7r3_shutter_sfx_count()) {
                int cnt = a7r3_shutter_sfx_rescan_sd_sync();
                format_scan_strings(cnt);
                a7r3_shutter_sfx_select(0);
            } else {
                a7r3_shutter_sfx_select(val);
            }
            return 1;
        case PROC_ID_EXT_SFX_RESCAN:
            return 1;
        default:
            return 1;
        }
    }
    {
        int r = g_real_set_value(mgr, proc_id, val);
        if (proc_id == 0) {
            int c = size43_class_of(val);
            if (r && c >= 0)
                g_size43_class = c;
            a7r3_log_hex("SDK_SZSET=", ((unsigned long)((unsigned)val & 0xffffu) << 8) | ((unsigned)r & 0xffu));
        }
        return r;
    }
}

/* Live aspect value from the real firmware (proc 3): 0=4:3, 1=3:2, 2=16:9, 3=1:1; -1 if unavailable.
 * (get_value returns 1 on success.) */
static int size43_aspect_value(void *mgr)
{
    int v = -1;
    if (g_real_get_value && g_real_get_value(mgr, 3, &v) && v >= 0 && v <= 3)
        return v;
    return -1;
}

/* The three 4:3 JPEG-size values (L_38M / M_16M / S_9_4M). The firmware reports them as disabled for
 * proc 0 even in 4:3, which makes the menu draw dots without labels; unlock them only while 4:3 is active. */
static int size43_is_our_value(void *mgr, int proc_id, int val)
{
    return proc_id == 0 && (val == 0x5b || val == 0x5d || val == 0x5e) && size43_aspect_value(mgr) == 2; /* get_value(3): 3:2=0, 16:9=1, 4:3=2, 1:1=3 */
}

/* ---- diagnostic probe (log only, never changes a return value): which proc_id asks about the
 * JPEG-size values and what does the real firmware answer? Deduplicated, max 48 distinct lines. */
static unsigned g_szprobe_seen[48];
static unsigned g_szprobe_n;
static int g_szprobe_aspect = -2;

static int szprobe_interesting(int val)
{
    return val == 0x56 || val == 0x58 || val == 0x5a || val == 0x5b || val == 0x5d || val == 0x5e;
}

static void szprobe_log(void *mgr, const char *prefix, int kind, int proc_id, int val, int ret)
{
    unsigned key = ((unsigned)kind << 28) | (((unsigned)proc_id & 0xfffu) << 16) |
                   (((unsigned)val & 0xffu) << 8) | ((unsigned)ret & 0xffu);
    unsigned i;
    int asp;

    if (!szprobe_interesting(val))
        return;
    asp = size43_aspect_value(mgr);
    if (asp != g_szprobe_aspect) {
        g_szprobe_aspect = asp;
        a7r3_log_hex("SDK_SZPROBE_ASPECT=", (unsigned long)(unsigned)asp);
    }
    key ^= ((unsigned)(asp & 0xf) << 24);
    for (i = 0u; i < g_szprobe_n; i++)
        if (g_szprobe_seen[i] == key)
            return;
    if (g_szprobe_n >= 48u)
        return;
    g_szprobe_seen[g_szprobe_n++] = key;
    a7r3_log_hex(prefix, ((unsigned long)((unsigned)proc_id & 0xfffu) << 16) |
                         ((unsigned long)((unsigned)val & 0xffu) << 8) | ((unsigned)ret & 0xffu));
}

__attribute__((noinline))
static int mgr_is_grayout_hook(void *mgr, int proc_id)
{
    if (proc_id == PROC_ID_EXT_DUAL_HUD && !a7r3_dual_hud_has_payload())
        return 1;
    if (is_ext_proc(proc_id))
        return 0;
    return g_real_is_grayout(mgr, proc_id);
}

__attribute__((noinline))
static int mgr_is_grayout_val_hook(void *mgr, int proc_id, int val)
{
    if (proc_id == PROC_ID_EXT_DUAL_HUD && !a7r3_dual_hud_has_payload())
        return 1;
    if (is_ext_proc(proc_id))
        return 0;
    {
        int r = g_real_is_grayout_val(mgr, proc_id, val);
        szprobe_log(mgr, "SDK_SZPROBE_GRAY=", 1, proc_id, val, r);
        if (size43_is_our_value(mgr, proc_id, val))
            return 0;
        return r;
    }
}

__attribute__((noinline))
static int mgr_is_disable_hook(void *mgr, int proc_id)
{
    if (is_ext_proc(proc_id))
        return 0;
    return g_real_is_disable(mgr, proc_id);
}

__attribute__((noinline))
static int mgr_is_disable_val_hook(void *mgr, int proc_id, int val)
{
    if (proc_id == PROC_ID_EXT_SFX_SELECT) {
        int cnt = a7r3_shutter_sfx_count();
        int vis = (cnt < 2) ? 2 : cnt;
        return (val >= 0 && val < vis) ? 0 : 1;
    }
    if (is_ext_proc(proc_id))
        return 0;
    {
        int r = g_real_is_disable_val(mgr, proc_id, val);
        szprobe_log(mgr, "SDK_SZPROBE_DIS=", 2, proc_id, val, r);
        if (size43_is_our_value(mgr, proc_id, val))
            return 0;
        return r;
    }
}

__attribute__((noinline))
static int mgr_exec_hook(void *mgr, int proc_id)
{
    if (is_ext_proc(proc_id)) {
        g_mgr_hits++;
        a7r3_log_hex("SDK_TAB7_EXEC=", (unsigned long)(unsigned)proc_id);
        switch (proc_id) {
        case PROC_ID_EXT_SFX_PREVIEW:
            a7r3_shutter_sfx_preview();
            return 1;
        case PROC_ID_EXT_SFX_RESCAN:
            a7r3_shutter_sfx_rescan_sd();
            return 1;
        case PROC_ID_EXT_RESET_ALL:
            a7r3_input_set_ev_dial_shield(0);
            a7r3_dual_hud_set_enabled(0);
            a7r3_pb_focus_set_enabled(0);
            a7r3_menu_touch_set_enabled(0);
            a7r3_shutter_sfx_reset();
            return 1;
        default:
            return 1;
        }
    }
    return g_real_exec(mgr, proc_id);
}

/* =========================================================================
 * Native 4:3 & 1:1 Aspect Ratio Unlock (per-instance + getSubNode vtable hook)
 * ========================================================================= */

static void aspect_lock_acquire(void)
{
    while (__sync_lock_test_and_set(&g_aspect_lock, 1u) != 0u)
        ;
}

static void aspect_lock_release(void)
{
    __sync_lock_release(&g_aspect_lock);
}

static void aspect43_11_upgrade_node(struct cmn_setting_node *node)
{
    const struct cmn_setting_props *root_props;
    const struct cmn_setting_node *c0;
    const struct cmn_setting_node *c1;
    struct aspect_patch_slot *slot;
    unsigned i;
    int patched = 0;

    if (!g_cc_base || !node || !a7r3_pm_writable(node, sizeof(*node)))
        return;

    root_props = (const struct cmn_setting_props *)(g_cc_base + CC_ASPECT_ROOT_PROPS_OFF);
    if (node->properties != root_props)
        return;

    if (node->count != 2 || !node->children ||
        !a7r3_pm_readable(node->children, 2u * sizeof(void *)))
        return;

    c0 = (const struct cmn_setting_node *)node->children[0];
    c1 = (const struct cmn_setting_node *)node->children[1];
    if (!c0 || !c1 ||
        !a7r3_pm_readable(c0, sizeof(*c0)) ||
        !a7r3_pm_readable(c1, sizeof(*c1)))
        return;

    if (c0->properties != (const struct cmn_setting_props *)(g_cc_base + CC_ASPECT_3_2_PROPS_OFF) ||
        c1->properties != (const struct cmn_setting_props *)(g_cc_base + CC_ASPECT_16_9_PROPS_OFF))
        return;

    aspect_lock_acquire();
    for (i = 0u; i < g_aspect_slot_cnt; i++) {
        if (g_aspect_slots[i].node == node)
            break;
    }
    if (node->count == 2 && i == g_aspect_slot_cnt && g_aspect_slot_cnt < ASPECT_PATCH_MAX) {
        int child_depth = (c0->depth > 0) ? c0->depth : (node->depth + 1);
        slot = &g_aspect_slots[g_aspect_slot_cnt++];
        slot->node = node;
        slot->orig_children = node->children;
        slot->orig_count = node->count;

        slot->node43.vptr = c0->vptr;
        slot->node43.children = NULL;
        slot->node43.count = 0;
        slot->node43.properties = (const struct cmn_setting_props *)(g_cc_base + CC_ASPECT_4_3_PROPS_OFF);
        slot->node43.parent = node;
        slot->node43.depth = child_depth;
        slot->node43.selected = -1;
        slot->node43.selectable = 3;
        slot->node43.physical = 3;
        slot->node43.state = 1u;

        slot->node11.vptr = c0->vptr;
        slot->node11.children = NULL;
        slot->node11.count = 0;
        slot->node11.properties = (const struct cmn_setting_props *)(g_cc_base + CC_ASPECT_1_1_PROPS_OFF);
        slot->node11.parent = node;
        slot->node11.depth = child_depth;
        slot->node11.selected = -1;
        slot->node11.selectable = 4;
        slot->node11.physical = 4;
        slot->node11.state = 1u;

        slot->children4[0] = (void *)c0;
        slot->children4[1] = (void *)c1;
        slot->children4[2] = &slot->node43;
        slot->children4[3] = &slot->node11;

        a7r3_dsb();
        node->children = slot->children4;
        a7r3_dsb();
        node->count = 4;
        a7r3_dsb();
        patched = 1;
    }
    aspect_lock_release();

    if (patched)
        a7r3_log_hex("SDK_ASPECT43_11_PATCH=", (unsigned long)(uintptr_t)node);
}

static void aspect43_11_walk_tree(struct cmn_setting_node *node, int depth)
{
    int i;

    if (!node || depth > 5 || !a7r3_pm_readable(node, sizeof(*node)))
        return;

    if (node->properties == (const struct cmn_setting_props *)(g_cc_base + CC_ASPECT_ROOT_PROPS_OFF)) {
        aspect43_11_upgrade_node(node);
        return;
    }

    if (node->count > 0 && node->count <= 64 && node->children &&
        a7r3_pm_readable(node->children, (size_t)node->count * sizeof(void *))) {
        for (i = 0; i < node->count; i++)
            aspect43_11_walk_tree((struct cmn_setting_node *)node->children[i], depth + 1);
    }
}

__attribute__((noinline))
static int aspect_getsub_hook(struct cmn_setting_node *self,
                              void ***out_children, int *out_count)
{
    if (self && g_cc_base &&
        self->count == 2 &&
        self->properties == (const struct cmn_setting_props *)(g_cc_base + CC_ASPECT_ROOT_PROPS_OFF)) {
        aspect43_11_upgrade_node(self);
    }
    return g_real_aspect_getsub(self, out_children, out_count);
}

static void aspect43_11_install(void)
{
    unsigned long cc_base;
    volatile unsigned long *vt_slot;

    cc_base = a7r3_mod_base("/CautionConfig.so");
    if (!cc_base) {
        a7r3_log_hex("SDK_ASPECT43_11_SKIP=", 1UL);
        return;
    }

    g_cc_base = cc_base;
    aspect43_11_walk_tree(g_root_node, 0);
    aspect43_11_upgrade_node((struct cmn_setting_node *)(cc_base + CC_ASPECT_ROOT_OFF));

    vt_slot = (volatile unsigned long *)(cc_base + CC_ASPECT_VTABLE_GETSUB_SLOT);
    if (a7r3_pm_writable((const void *)vt_slot, 4u) &&
        *vt_slot == (cc_base + CC_GETSUB_REAL)) {
        g_orig_aspect_getsub = *vt_slot;
        g_real_aspect_getsub = (aspect_getsub_fn)(uintptr_t)(*vt_slot);
        a7r3_dsb();
        *vt_slot = (unsigned long)(uintptr_t)&aspect_getsub_hook;
        a7r3_dsb();
        g_aspect_getsub_slot = vt_slot;
        a7r3_log_hex("SDK_ASPECT43_11_VTHOOK=", 1UL);
    } else {
        a7r3_log_hex("SDK_ASPECT43_11_VT_MISMATCH=",
                     a7r3_pm_readable((const void *)vt_slot, 4u) ? *vt_slot : 0UL);
    }

    a7r3_log_hex("SDK_ASPECT43_11_UNLOCK=", (unsigned long)g_aspect_slot_cnt);
}

static void aspect43_11_remove(void)
{
    unsigned i;

    if (g_aspect_getsub_slot) {
        *g_aspect_getsub_slot = g_orig_aspect_getsub;
        a7r3_dsb();
        a7r3_nanosleep_ms(10u);
        g_aspect_getsub_slot = NULL;
    }

    aspect_lock_acquire();
    for (i = 0u; i < g_aspect_slot_cnt; i++) {
        struct cmn_setting_node *node = g_aspect_slots[i].node;
        if (node && a7r3_pm_writable(node, sizeof(*node))) {
            if (node->selected > 2)
                node->selected = 1;
            node->count = g_aspect_slots[i].orig_count;
            a7r3_dsb();
            node->children = g_aspect_slots[i].orig_children;
            a7r3_dsb();
        }
    }
    g_aspect_slot_cnt = 0u;
    aspect_lock_release();

    g_cc_base = 0UL;
    a7r3_log_hex("SDK_ASPECT43_11_RESTORE=", 1UL);
}

/* =========================================================================
 * Native Still Image Size 4:3 L/M/S JPEG entries (per-node + getSubNode vtable hook)
 * ========================================================================= */

struct size_patch_slot {
    struct cmn_setting_node *node;
    void **orig_children;
    int orig_count;
    void *children15[CC_SIZE_ORIG_COUNT + CC_SIZE_ADD_COUNT];
    struct cmn_setting_node node_new[CC_SIZE_ADD_COUNT];
};

static volatile unsigned long *g_size_getsub_slot;
static unsigned long g_orig_size_getsub;
static aspect_getsub_fn g_real_size_getsub;
static volatile unsigned g_size_lock;
static struct size_patch_slot g_size_slots[SIZE_PATCH_MAX];
static unsigned g_size_slot_cnt;
static int g_size_src_bad_logged;

static void size_lock_acquire(void)
{
    while (__sync_lock_test_and_set(&g_size_lock, 1u) != 0u)
        ;
}

static void size_lock_release(void)
{
    __sync_lock_release(&g_size_lock);
}

static void size43_upgrade_node(struct cmn_setting_node *node)
{
    const struct cmn_setting_props *root_props;
    const struct cmn_setting_node *src[CC_SIZE_ADD_COUNT];
    const struct cmn_setting_node *c0;
    unsigned i;
    int k;
    int patched = 0;

    if (!g_cc_base || !node || !a7r3_pm_writable(node, sizeof(*node)))
        return;

    root_props = (const struct cmn_setting_props *)(g_cc_base + CC_SIZE_ROOT_PROPS_OFF);
    if (node->properties != root_props || node->count != CC_SIZE_ORIG_COUNT ||
        !node->children ||
        !a7r3_pm_readable(node->children, (size_t)CC_SIZE_ORIG_COUNT * sizeof(void *)))
        return;

    c0 = (const struct cmn_setting_node *)node->children[0];
    if (!c0 || !a7r3_pm_readable(c0, sizeof(*c0)))
        return;

    src[0] = (const struct cmn_setting_node *)(g_cc_base + CC_SIZE_SRC_L_OFF);
    src[1] = (const struct cmn_setting_node *)(g_cc_base + CC_SIZE_SRC_M_OFF);
    src[2] = (const struct cmn_setting_node *)(g_cc_base + CC_SIZE_SRC_S_OFF);
    for (k = 0; k < CC_SIZE_ADD_COUNT; k++) {
        if (!a7r3_pm_readable(src[k], sizeof(struct cmn_setting_node)) ||
            src[k]->vptr == 0u || src[k]->properties == NULL) {
            if (!g_size_src_bad_logged) {
                g_size_src_bad_logged = 1;
                a7r3_log_hex("SDK_SIZE43_SRC_BAD=", (unsigned long)k);
            }
            return;
        }
    }

    size_lock_acquire();
    for (i = 0u; i < g_size_slot_cnt; i++) {
        if (g_size_slots[i].node == node)
            break;
    }
    if (node->count == CC_SIZE_ORIG_COUNT && i == g_size_slot_cnt &&
        g_size_slot_cnt < SIZE_PATCH_MAX) {
        struct size_patch_slot *slot = &g_size_slots[g_size_slot_cnt++];
        int child_depth = (c0->depth > 0) ? c0->depth : (node->depth + 1);

        slot->node = node;
        slot->orig_children = node->children;
        slot->orig_count = node->count;

        for (k = 0; k < CC_SIZE_ORIG_COUNT; k++)
            slot->children15[k] = node->children[k];

        for (k = 0; k < CC_SIZE_ADD_COUNT; k++) {
            struct cmn_setting_node *nn = &slot->node_new[k];
            nn->vptr = src[k]->vptr;
            nn->children = NULL;
            nn->count = 0;
            nn->properties = src[k]->properties;
            nn->parent = node;
            nn->depth = child_depth;
            nn->selected = -1;
            /* The static source nodes are never initialised by CautionConfig (selectable/physical/state
             * are all 0 in the live camera), so do not copy them. Siblings use 1-based list positions
             * (selectable == physical == index + 1) and state 1 = normal/enabled. */
            nn->selectable = CC_SIZE_ORIG_COUNT + k + 1;
            nn->physical = CC_SIZE_ORIG_COUNT + k + 1;
            nn->state = 1u;
            slot->children15[CC_SIZE_ORIG_COUNT + k] = nn;
        }

        a7r3_dsb();
        node->children = slot->children15;
        a7r3_dsb();
        node->count = CC_SIZE_ORIG_COUNT + CC_SIZE_ADD_COUNT;
        a7r3_dsb();
        patched = 1;
    }
    size_lock_release();

    if (patched)
        a7r3_log_hex("SDK_SIZE43_PATCH=", (unsigned long)(uintptr_t)node);
}

static void size43_walk_tree(struct cmn_setting_node *node, int depth)
{
    int i;

    if (!node || depth > 5 || !a7r3_pm_readable(node, sizeof(*node)))
        return;

    if (node->properties == (const struct cmn_setting_props *)(g_cc_base + CC_SIZE_ROOT_PROPS_OFF)) {
        size43_upgrade_node(node);
        return;
    }

    if (node->count > 0 && node->count <= 64 && node->children &&
        a7r3_pm_readable(node->children, (size_t)node->count * sizeof(void *))) {
        for (i = 0; i < node->count; i++)
            size43_walk_tree((struct cmn_setting_node *)node->children[i], depth + 1);
    }
}

__attribute__((noinline))
static int size_getsub_hook(struct cmn_setting_node *self,
                            void ***out_children, int *out_count)
{
    if (self && g_cc_base &&
        self->count == CC_SIZE_ORIG_COUNT &&
        self->properties == (const struct cmn_setting_props *)(g_cc_base + CC_SIZE_ROOT_PROPS_OFF)) {
        size43_upgrade_node(self);
    }
    return g_real_size_getsub(self, out_children, out_count);
}

/* The proc-0 (JPEG size) handler runs its own isDisable(val) (vtable[19]) inside setValue and rejects
 * (returns 0) any value the current aspect does not "own". Let the three 4:3 values through while 4:3 is active. */
#define VU2_SIZE_HANDLER_ISDIS_VAL_SLOT 0x00890c8cUL
#define VU2_SIZE_HANDLER_ISDIS_VAL_REAL 0x0044bcb9UL /* Thumb */
typedef int (*size_handler_isdis_val_fn)(void *self, int val);
static volatile unsigned long *g_size_h_slot;
static unsigned long g_size_h_orig;
static size_handler_isdis_val_fn g_real_size_h_isdis_val;
static void *g_size_mgr_obj;

__attribute__((noinline))
static int size_handler_isdis_val_hook(void *self, int val)
{
    int r = g_real_size_h_isdis_val(self, val);
    if (r && g_size_mgr_obj && (val == 0x5b || val == 0x5d || val == 0x5e) &&
        size43_aspect_value(g_size_mgr_obj) == 2) {
        static unsigned n_allow;
        static int diag_done;
        if (n_allow < 3u) {
            n_allow++;
            a7r3_log_hex("SDK_SZH_ALLOW=", (unsigned long)(unsigned)val);
        }
        if (!diag_done && g_vu2_base) {
            /* read-only getters of the proc-0 handler: stored aspect (key 0x156), mode, model code, and the
             * value the handler computes for size class 0/1/2 (0x69 = invalid) */
            int (*f_asp)(void *) = (int (*)(void *))(uintptr_t)(g_vu2_base + 0x0044b274UL + 1UL);
            int (*f_mode)(void *) = (int (*)(void *))(uintptr_t)(g_vu2_base + 0x0044b2f8UL + 1UL);
            int (*f_model)(void) = (int (*)(void))(uintptr_t)(g_vu2_base + 0x0028bb94UL + 1UL);
            int (*f_cur)(void *, int) = (int (*)(void *, int))(uintptr_t)(g_vu2_base + 0x0044b8f4UL + 1UL);
            diag_done = 1;
            a7r3_log_hex("SDK_SZH_ASP=", (unsigned long)(unsigned)f_asp(self));
            a7r3_log_hex("SDK_SZH_MODE=", (unsigned long)(unsigned)f_mode(self));
            a7r3_log_hex("SDK_SZH_MODEL=", (unsigned long)(unsigned)f_model());
            a7r3_log_hex("SDK_SZH_CUR=", ((unsigned long)(unsigned)f_cur(self, 0) << 16) |
                                         ((unsigned long)(unsigned)f_cur(self, 1) << 8) |
                                         (unsigned long)(unsigned)f_cur(self, 2));
        }
        return 0;
    }
    return r;
}

static void size43_install(void)
{
    volatile unsigned long *vt_slot;

    if (!g_cc_base) {
        a7r3_log_hex("SDK_SIZE43_SKIP=", 1UL);
        return;
    }

    g_size_src_bad_logged = 0;
    size43_walk_tree(g_root_node, 0);
    size43_upgrade_node((struct cmn_setting_node *)(g_cc_base + CC_SIZE_ROOT_OFF));

    vt_slot = (volatile unsigned long *)(g_cc_base + CC_SIZE_VTABLE_GETSUB_SLOT);
    if (a7r3_pm_writable((const void *)vt_slot, 4u) &&
        *vt_slot == (g_cc_base + CC_GETSUB_REAL)) {
        g_orig_size_getsub = *vt_slot;
        g_real_size_getsub = (aspect_getsub_fn)(uintptr_t)(*vt_slot);
        a7r3_dsb();
        *vt_slot = (unsigned long)(uintptr_t)&size_getsub_hook;
        a7r3_dsb();
        g_size_getsub_slot = vt_slot;
        a7r3_log_hex("SDK_SIZE43_VTHOOK=", 1UL);
    } else {
        a7r3_log_hex("SDK_SIZE43_VT_MISMATCH=",
                     a7r3_pm_readable((const void *)vt_slot, 4u) ? *vt_slot : 0UL);
    }

    {
        volatile unsigned long *hs = (volatile unsigned long *)(g_vu2_base + VU2_SIZE_HANDLER_ISDIS_VAL_SLOT);
        if (g_size_mgr_obj && a7r3_pm_writable((const void *)hs, 4u) &&
            *hs == (g_vu2_base + VU2_SIZE_HANDLER_ISDIS_VAL_REAL)) {
            g_size_h_orig = *hs;
            g_real_size_h_isdis_val = (size_handler_isdis_val_fn)(uintptr_t)(*hs);
            a7r3_dsb();
            *hs = (unsigned long)(uintptr_t)&size_handler_isdis_val_hook;
            a7r3_dsb();
            g_size_h_slot = hs;
            a7r3_log_hex("SDK_SIZE43_HHOOK=", 1UL);
        } else {
            a7r3_log_hex("SDK_SIZE43_HMISMATCH=", a7r3_pm_readable((const void *)hs, 4u) ? *hs : 0UL);
        }
    }

    a7r3_log_hex("SDK_SIZE43_UNLOCK=", (unsigned long)g_size_slot_cnt);
}

static void size43_remove(void)
{
    unsigned i;

    if (g_size_h_slot) {
        *g_size_h_slot = g_size_h_orig;
        a7r3_dsb();
        a7r3_nanosleep_ms(10u);
        g_size_h_slot = NULL;
    }

    if (g_size_getsub_slot) {
        *g_size_getsub_slot = g_orig_size_getsub;
        a7r3_dsb();
        a7r3_nanosleep_ms(10u);
        g_size_getsub_slot = NULL;
    }

    size_lock_acquire();
    for (i = 0u; i < g_size_slot_cnt; i++) {
        struct cmn_setting_node *node = g_size_slots[i].node;
        if (node && a7r3_pm_writable(node, sizeof(*node))) {
            if (node->selected >= g_size_slots[i].orig_count)
                node->selected = 0;
            node->count = g_size_slots[i].orig_count;
            a7r3_dsb();
            node->children = g_size_slots[i].orig_children;
            a7r3_dsb();
        }
    }
    g_size_slot_cnt = 0u;
    size_lock_release();

    a7r3_log_hex("SDK_SIZE43_RESTORE=", 1UL);
}

int a7r3_native_tab7_install(void)
{
    unsigned long vu2_base, obj_base;
    struct cmn_setting_node *root;
    volatile unsigned char *mgr_guard;
    volatile unsigned long *mgr_inst;
    volatile unsigned long *mlt_slot;
    volatile unsigned long *text_slot;
    const unsigned long *orig_mgr_vt;
    unsigned i;

    if (g_tab7_installed)
        return 0;

    vu2_base = a7r3_mod_base("/viewUnified2.so");
    obj_base = a7r3_mod_base("/libObj.so");
    if (!vu2_base || !obj_base) {
        a7r3_log_str("SDK_TAB7_NO_MOD\n");
        return -1;
    }
    g_vu2_base = vu2_base;
    g_obj_base = obj_base;
    g_icon_set_scaling = (gen_icon_set_bool_fn)(obj_base + LIBOBJ_ICON_SET_SCALING);
    g_icon_set_filter  = (gen_icon_set_bool_fn)(obj_base + LIBOBJ_ICON_SET_FILTER);

    {
        res_get_img_size_fn get_sz = (res_get_img_size_fn)(obj_base + LIBOBJ_RES_GET_IMG_SIZE);
        uint16_t bg_w = 0u, bg_h = 0u, ref_w = 0u, ref_h = 0u;
        g_tab7_fg_w = 0u;
        g_tab7_fg_h = 0u;
        get_sz(SONY_TAB7_BG_NORM, &bg_w, &bg_h);
        get_sz(SONY_TAB7_FG_ICON, &g_tab7_fg_w, &g_tab7_fg_h);
        get_sz(0x020cc117u, &ref_w, &ref_h);
        a7r3_log_hex("SDK_TAB7_BG_SZ=", ((unsigned long)bg_w << 16) | bg_h);
        a7r3_log_hex("SDK_TAB7_FG_SZ=", ((unsigned long)g_tab7_fg_w << 16) | g_tab7_fg_h);
        a7r3_log_hex("SDK_TAB7_REF_SZ=", ((unsigned long)ref_w << 16) | ref_h);
    }

    /* 1. Verify CmnViewSettingNode menu root */
    root = (struct cmn_setting_node *)(vu2_base + VU2_MENU_ROOT_OFF);
    if (!a7r3_pm_writable(root, sizeof(*root)) ||
        root->count != 6 || !root->children ||
        !a7r3_pm_readable(root->children, 6u * sizeof(void *))) {
        a7r3_log_str("SDK_TAB7_BAD_ROOT\n");
        return -2;
    }

    /* 2. Hook TextSprite::SetString(res_id) GOT in libObj.so */
    text_slot = (volatile unsigned long *)(obj_base + LIBOBJ_TEXT_SETSTR_ID_GOT);
    if (!a7r3_pm_writable((const void *)text_slot, 4u)) {
        a7r3_log_str("SDK_TAB7_BAD_TEXT_GOT\n");
        return -3;
    }
    g_orig_text_setstr_got = *text_slot;
    g_real_text_setstr_id = (text_setstr_id_fn)(obj_base + LIBOBJ_TEXT_SETSTR_ID_REAL);
    g_real_text_setstr_cstr = (text_setstr_cstr_fn)(obj_base + LIBOBJ_TEXT_SETSTR_CSTR_REAL);
    a7r3_dsb();
    *text_slot = (unsigned long)(uintptr_t)&tab7_text_setstr_hook;
    a7r3_dsb();
    g_text_setstr_got = text_slot;
    a7r3_log_hex("SDK_TAB7_TEXT_HOOK=", 1UL);

    /* 3. Hook CmnViewProcessDataMgr singleton vptr in viewUnified2.so */
    mgr_guard = (volatile unsigned char *)(vu2_base + VU2_PROC_MGR_GUARD);
    mgr_inst  = (volatile unsigned long *)(vu2_base + VU2_PROC_MGR_INST);
    if (!a7r3_pm_readable((const void *)mgr_guard, 8u) ||
        (*mgr_guard & 1u) == 0u ||
        !a7r3_pm_writable((const void *)mgr_inst, 4u) ||
        *mgr_inst != (vu2_base + VU2_PROC_MGR_VPTR)) {
        a7r3_log_hex("SDK_TAB7_MGR_ERR=", a7r3_pm_readable((const void *)mgr_inst, 4u) ? *mgr_inst : 0UL);
        a7r3_native_tab7_remove();
        return -4;
    }
    orig_mgr_vt = (const unsigned long *)(vu2_base + VU2_PROC_MGR_VPTR - 8UL);
    if (!a7r3_pm_readable(orig_mgr_vt, PROC_MGR_VT_COPY_WORDS * 4u)) {
        a7r3_native_tab7_remove();
        return -4;
    }
    for (i = 0u; i < PROC_MGR_VT_COPY_WORDS; i++)
        g_mgr_vt_raw[i] = orig_mgr_vt[i];

    g_real_get_value      = (mgr_get_value_fn)orig_mgr_vt[2u + 3u];
    g_real_is_grayout     = (mgr_query_fn)    orig_mgr_vt[2u + 9u];
    g_real_is_grayout_val = (mgr_query_val_fn)orig_mgr_vt[2u + 11u];
    g_real_is_disable     = (mgr_query_fn)    orig_mgr_vt[2u + 13u];
    g_real_is_disable_val = (mgr_query_val_fn)orig_mgr_vt[2u + 14u];
    g_real_set_value      = (mgr_set_value_fn)orig_mgr_vt[2u + 17u];
    g_real_exec           = (mgr_exec_fn)     orig_mgr_vt[2u + 21u];

    g_mgr_vt_raw[2u + 3u]  = (unsigned long)(uintptr_t)&mgr_get_value_hook;
    g_mgr_vt_raw[2u + 9u]  = (unsigned long)(uintptr_t)&mgr_is_grayout_hook;
    g_mgr_vt_raw[2u + 11u] = (unsigned long)(uintptr_t)&mgr_is_grayout_val_hook;
    g_mgr_vt_raw[2u + 13u] = (unsigned long)(uintptr_t)&mgr_is_disable_hook;
    g_mgr_vt_raw[2u + 14u] = (unsigned long)(uintptr_t)&mgr_is_disable_val_hook;
    g_mgr_vt_raw[2u + 17u] = (unsigned long)(uintptr_t)&mgr_set_value_hook;
    g_mgr_vt_raw[2u + 21u] = (unsigned long)(uintptr_t)&mgr_exec_hook;

    g_orig_mgr_vptr = *mgr_inst;
    g_mgr_vptr_slot = mgr_inst;
    a7r3_dsb();
    *mgr_inst = (unsigned long)(uintptr_t)&g_mgr_vt_raw[2];
    a7r3_dsb();
    a7r3_log_hex("SDK_TAB7_MGR_HOOK=", 1UL);

    /* 4. Hook PAS_MenuListTab layout updater vtable slot */
    mlt_slot = (volatile unsigned long *)(vu2_base + VU2_MLT_UPDATE_SLOT);
    if (!a7r3_pm_writable((const void *)mlt_slot, 4u) ||
        *mlt_slot != (vu2_base + VU2_MLT_UPDATE_REAL)) {
        a7r3_log_hex("SDK_TAB7_MLT_MISMATCH=", a7r3_pm_readable((const void *)mlt_slot, 4u) ? *mlt_slot : 0UL);
        a7r3_native_tab7_remove();
        return -5;
    }
    g_orig_mlt_update = *mlt_slot;
    g_real_mlt_update = (mlt_update_fn)(vu2_base + VU2_MLT_UPDATE_REAL);
    g_mlt_place_wgt = (mlt_place_wgt_fn)(vu2_base + VU2_MLT_PLACE_WGT_REAL);
    g_mlt_get_row_cnt = (mlt_get_row_cnt_fn)(vu2_base + VU2_MLT_GET_ROW_CNT_REAL);
    a7r3_dsb();
    *mlt_slot = (unsigned long)(uintptr_t)&tab7_mlt_update_hook;
    a7r3_dsb();
    g_mlt_update_slot = mlt_slot;
    a7r3_log_hex("SDK_TAB7_MLT_HOOK=", 1UL);

    /* 4b. Hook PAS_MenuListPopup::openMenuPopup GOT in viewUnified2.so */
    {
        volatile unsigned long *pop_slot =
            (volatile unsigned long *)(vu2_base + VU2_POPUP_OPEN_GOT);
        unsigned long cur_pop = 0UL;
        if (!a7r3_pm_writable((const void *)pop_slot, 4u)) {
            a7r3_log_hex("SDK_TAB7_POPUP_MISMATCH=", 0UL);
            a7r3_native_tab7_remove();
            return -6;
        }
        cur_pop = *pop_slot;
        /* R_ARM_JUMP_SLOT may still point to .plt[0] before first popup open on cold boot. */
        if (cur_pop != (vu2_base + VU2_POPUP_OPEN_REAL) &&
            cur_pop != (vu2_base + VU2_POPUP_OPEN_PLT0)) {
            a7r3_log_hex("SDK_TAB7_POPUP_MISMATCH=", cur_pop);
            a7r3_native_tab7_remove();
            return -6;
        }
        g_orig_popup_open_got = cur_pop;
        g_real_popup_open = (popup_open_fn)(uintptr_t)(vu2_base + VU2_POPUP_OPEN_REAL);
        a7r3_dsb();
        *pop_slot = (unsigned long)(uintptr_t)&tab7_popup_open_hook;
        a7r3_dsb();
        g_popup_open_got = pop_slot;
        a7r3_log_hex("SDK_TAB7_POPUP_HOOK=", 1UL);
    }

    /* 5. Build native sub-tree & extend menu root from 6 to 7 tabs */
    build_native_tree_nodes(root->vptr);
    for (i = 0u; i < 6u; i++)
        g_root_children7[i] = root->children[i];
    g_root_children7[6] = &g_tab7_node;

    g_orig_root_children = root->children;
    g_orig_root_count = root->count;
    g_root_node = root;

    a7r3_dsb();
    root->children = g_root_children7;
    a7r3_dsb();
    root->count = 7;
    a7r3_dsb();

    g_tab7_installed = 1;
    aspect43_11_install();
    g_size_mgr_obj = (void *)mgr_inst;
    size43_install();
    a7r3_log_hex("SDK_TAB7_INSTALLED=", 1UL);
    return 0;
}

void a7r3_native_tab7_remove(void)
{
    size43_remove();
    aspect43_11_remove();

    if (g_root_node && g_orig_root_children) {
        if (g_root_node->selected >= 6)
            g_root_node->selected = 0;
        g_root_node->count = g_orig_root_count;
        a7r3_dsb();
        g_root_node->children = g_orig_root_children;
        a7r3_dsb();
        g_root_node = NULL;
        g_orig_root_children = NULL;
    }

    if (g_popup_open_got) {
        *g_popup_open_got = g_orig_popup_open_got;
        g_popup_open_got = NULL;
    }
    g_last_mlt = NULL;
    g_scan_popup_opening = 0;

    if (g_mlt_update_slot) {
        *g_mlt_update_slot = g_orig_mlt_update;
        g_mlt_update_slot = NULL;
    }
    if (g_mgr_vptr_slot) {
        *g_mgr_vptr_slot = g_orig_mgr_vptr;
        g_mgr_vptr_slot = NULL;
    }
    if (g_text_setstr_got) {
        *g_text_setstr_got = g_orig_text_setstr_got;
        g_text_setstr_got = NULL;
    }

    a7r3_dsb();
    a7r3_nanosleep_ms(30u);

    if (g_tab7_installed) {
        a7r3_log_hex("SDK_TAB7_RESTORED=", 1UL);
        g_tab7_installed = 0;
    }
}

int a7r3_native_tab7_take_stats(unsigned *out_mlt_hits, unsigned *out_mgr_hits,
                                unsigned *out_text_hits)
{
    unsigned m = g_mlt_hits;
    unsigned g = g_mgr_hits;
    unsigned t = g_text_hits;
    if (m == g_last_mlt_hits && g == g_last_mgr_hits && t == g_last_text_hits)
        return 0;
    g_last_mlt_hits = m;
    g_last_mgr_hits = g;
    g_last_text_hits = t;
    if (out_mlt_hits)
        *out_mlt_hits = m;
    if (out_mgr_hits)
        *out_mgr_hits = g;
    if (out_text_hits)
        *out_text_hits = t;
    return 1;
}

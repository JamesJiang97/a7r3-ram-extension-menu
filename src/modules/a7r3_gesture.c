#include "a7r3_gesture.h"
#include "a7r3_input.h"
#include "a7r3_pb_focus.h"
#include "a7r3_menu_touch.h"
#include "a7r3_sys.h"

#define SWIPE_MIN_DX      80
#define SWIPE_MAX_MS      400u
#define SWIPE_COOLDOWN_MS 300u

enum { GES_IDLE, GES_TRACK };

static int g_ges_installed;
static volatile int g_ges_enabled;
static int g_state;
static int g_start_x, g_start_y;
static unsigned g_start_ms;
static int g_cur_x, g_cur_y;
static unsigned g_last_swipe_ms;
static volatile unsigned g_ges_swipes;

void a7r3_gesture_install(void)
{
    g_ges_installed = 1;
    g_state = GES_IDLE;
    g_ges_enabled = 1;
    a7r3_input_set_gesture_watch(1);
    a7r3_log_hex("SDK_GESTURE_EN=", 1UL);
}

void a7r3_gesture_remove(void)
{
    a7r3_input_set_gesture_watch(0);
    g_ges_enabled = 0;
    g_ges_installed = 0;
    g_state = GES_IDLE;
}

void a7r3_gesture_set_enabled(int enable)
{
    int on = enable ? 1 : 0;
    if (on == g_ges_enabled)
        return;
    g_ges_enabled = on;
    a7r3_input_set_gesture_watch(on);
    g_state = GES_IDLE;
    a7r3_log_hex("SDK_GESTURE_EN=", (unsigned long)on);
}

int a7r3_gesture_get_enabled(void)
{
    return g_ges_enabled;
}

static void fire_swipe(int dx)
{
    unsigned key;
    unsigned now = a7r3_now_ms();

    if ((unsigned)(now - g_last_swipe_ms) < SWIPE_COOLDOWN_MS)
        return;

    if (a7r3_menu_touch_menu_open()) {
        key = (dx > 0) ? A7R3_KEY_LEFT : A7R3_KEY_RIGHT;
        a7r3_log_hex("SDK_GES_CTX=", 1UL);
    } else if (a7r3_pb_focus_in_playback()) {
        key = (dx > 0) ? A7R3_KEY_LEFT : A7R3_KEY_RIGHT;
        a7r3_log_hex("SDK_GES_CTX=", 2UL);
    } else {
        a7r3_log_hex("SDK_GES_CTX=", 0UL);
        return;
    }

    a7r3_input_drain_taps();
    a7r3_input_send_key_click(key, 20u);
    g_last_swipe_ms = now;
    g_ges_swipes++;
    a7r3_log_hex("SDK_GESTURE_SWIPE=", (unsigned long)(dx > 0 ? 1u : 0u));
}

void a7r3_gesture_tick(void)
{
    struct a7r3_gesture_raw ev;

    if (!g_ges_installed || !g_ges_enabled)
        return;

    while (a7r3_input_poll_gesture_raw(&ev)) {
        if (ev.phase == 1) {
            if (g_state == GES_IDLE) {
                g_state = GES_TRACK;
                g_start_x = ev.x;
                g_start_y = ev.y;
                g_start_ms = ev.ms;
            }
            g_cur_x = ev.x;
            g_cur_y = ev.y;
        } else if (ev.phase == 2) {
            g_cur_x = ev.x;
            g_cur_y = ev.y;
        } else {
            if (g_state == GES_TRACK) {
                int end_x = ev.x;
                int end_y = ev.y;
                int dx = end_x - g_start_x;
                int dy = end_y - g_start_y;
                int adx = dx < 0 ? -dx : dx;
                int ady = dy < 0 ? -dy : dy;
                unsigned dur = ev.ms - g_start_ms;
                if (adx < SWIPE_MIN_DX && g_cur_x != g_start_x) {
                    dx = g_cur_x - g_start_x;
                    dy = g_cur_y - g_start_y;
                    adx = dx < 0 ? -dx : dx;
                    ady = dy < 0 ? -dy : dy;
                }
                if (adx >= SWIPE_MIN_DX && adx >= 2 * ady &&
                    dur <= SWIPE_MAX_MS) {
                    fire_swipe(dx);
                }
                a7r3_log_hex("SDK_GES_EVAL=",
                    (((unsigned long)(unsigned)(dx + 500) & 0xffffu) << 16) |
                    ((unsigned long)(unsigned)(dy + 500) & 0xffffu));
                a7r3_log_hex("SDK_GES_DUR=", (unsigned long)dur);
            }
            g_state = GES_IDLE;
        }
    }
}
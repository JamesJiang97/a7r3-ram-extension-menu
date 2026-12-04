#ifndef A7R3_ASPECT43_H
#define A7R3_ASPECT43_H

int  a7r3_aspect43_install(void);
void a7r3_aspect43_remove(void);
int  a7r3_aspect43_is_ready(void);
int  a7r3_aspect43_get_enabled(void);
void a7r3_aspect43_set_enabled(int on);
void a7r3_aspect43_reset(void);
void a7r3_aspect43_on_menu_root(void *menu_root);
void a7r3_aspect43_on_popup_open(void *node);

#endif /* A7R3_ASPECT43_H */

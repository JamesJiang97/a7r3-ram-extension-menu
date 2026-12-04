#ifndef A7R3_BULB14_H
#define A7R3_BULB14_H

int  a7r3_bulb14_install(void);
void a7r3_bulb14_remove(void);
void a7r3_bulb14_reset(void);

int  a7r3_bulb14_is_ready(void);
int  a7r3_bulb14_get_enabled(void);
void a7r3_bulb14_set_enabled(int on);

#endif /* A7R3_BULB14_H */

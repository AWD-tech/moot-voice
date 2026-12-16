#pragma once
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
// One serialized renderer. Returned PCM must be released with moot_woof_free.
uint64_t moot_woof_token(void);
void moot_woof_cancel(uint64_t token);
float *moot_woof_render(uint64_t token, const char *path, const char *text, const char *voice, int32_t *count);
void moot_woof_free(float *samples);
#ifdef __cplusplus
}
#endif

#include <builtins.h>
extern int keyjaya_bash_enable(void);
extern void keyjaya_bash_disable(void);
static int activate(WORD_LIST *args) {
    return args ? 2 : keyjaya_bash_enable();
}
void keyjaya_bash_builtin_unload(char *name) {
    (void)name;
    keyjaya_bash_disable();
}
static char *const doc[] = {"Enable immediate KeyJaya conversions in this interactive Foot Bash prompt.", 0};
struct builtin keyjaya_bash_struct = {
    "keyjaya_bash", activate, BUILTIN_ENABLED, doc, "keyjaya_bash", 0
};

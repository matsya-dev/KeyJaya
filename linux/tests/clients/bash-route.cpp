// Invoke the same gesture router as Fcitx in the private compositor test.
namespace keyjaya::bash { bool route(char action, bool ghostty); }
int main(int argc, char **) {
    return keyjaya::bash::route('W', argc == 2) ? 0 : 1;
}

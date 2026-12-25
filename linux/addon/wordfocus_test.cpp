#include "wordfocus.hpp"
#include <iostream>
int main(int argc, char **argv) {
    if(argc==2) {
        std::cout<<(keyjaya::focusedWordEditor(argv[1])?"active":"inactive")<<'\n';
        return 0;
    }
    using keyjaya::plausibleWordClient;
    return !(!plausibleWordClient("foot","wayland_v2") && !plausibleWordClient("not-chromium","dbus") &&
            !plausibleWordClient("","testfrontend") && plausibleWordClient("","wayland_v2") &&
            plausibleWordClient("chromium","dbus") && plausibleWordClient("chrome-word.cloud.microsoft__-Default","wayland_v2") &&
            plausibleWordClient("chrome-word.cloud.microsoft__fixture-Default","wayland_v2") &&
            plausibleWordClient("chrome-abcdefghijklmnopabcdefghijklmnop-Default","wayland_v2") &&
            !plausibleWordClient("chrome-abcdefghijklmnopabcdefghijklmnoz-Default","wayland_v2") &&
            !plausibleWordClient("chrome-word.cloud.microsoft.bad__fixture-Default","wayland_v2"));
}

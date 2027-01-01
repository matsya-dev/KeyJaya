#include "../legacy.hpp"
#include <fcitx-utils/standardpaths.h>
#include <iostream>

int main(int argc, char **argv) {
    if (argc != 2) return 2;
    std::string source;
    if (!std::getline(std::cin, source) || source.size() > 512 || !fcitx::utf8::validate(source)) return 2;
    try {
        keyjaya::ControlReader controls;
        controls.refresh();
        const auto &settings = controls.get();
        if (settings.paused) return 0;
        std::vector<std::string> choices;
        if (std::string_view(argv[1]) == "L") {
            if (settings.mode != keyjaya::OutputMode::Plain) {
                auto next = keyjaya::cycleLetterMode(source, settings.mode == keyjaya::OutputMode::Balaram);
                if (!next.empty()) choices.push_back(std::move(next));
            }
        } else if (std::string_view(argv[1]) == "W") {
            const auto file = fcitx::StandardPaths::global().locate(
                fcitx::StandardPathsType::PkgData, "keyjaya/conversion.idx");
            if (file.empty()) return 1;
            keyjaya::Dictionary dictionary(file.parent_path());
            keyjaya::PersonalTriggers personal;
            choices = keyjaya::terminalChoices(source, dictionary, personal, settings.mode, true);
        } else return 2;
        for (const auto &choice : choices) {
            if (!choice.empty() && choice.find_first_of("\r\n\t\x1b") == std::string::npos)
                std::cout << choice << '\n';
        }
    } catch (const std::exception &) { return 1; }
}

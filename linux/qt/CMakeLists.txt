include(GNUInstallDirs)
find_package(Qt6 REQUIRED COMPONENTS Core Gui DBus Widgets)
if(NOT TARGET Qt6::GuiPrivate)
    find_package(Qt6GuiPrivate CONFIG REQUIRED)
endif()
find_package(Fcitx5Qt6DBusAddons 5.1.17 REQUIRED)
find_package(PkgConfig REQUIRED)
find_package(Fcitx5Utils REQUIRED)
pkg_check_modules(KEYJAYA_QT_JSON REQUIRED IMPORTED_TARGET json-c)
pkg_check_modules(KEYJAYA_QT_GLIB REQUIRED IMPORTED_TARGET glib-2.0)
pkg_check_modules(KEYJAYA_XKB REQUIRED IMPORTED_TARGET xkbcommon)
pkg_check_modules(KEYJAYA_XCB IMPORTED_TARGET xcb)

# Use the same exact font-family table as Word (ScaGoudy Unicode is a distinct face).
set(font_table "${CMAKE_CURRENT_SOURCE_DIR}/../word-addin/encoding-fonts.tsv")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${font_table}")
file(STRINGS "${font_table}" font_rows REGEX "^[^#]+[	](balaram|ignore)$")
set(font_entries "")
foreach(row IN LISTS font_rows)
    string(REGEX REPLACE "[	]+" ";" fields "${row}")
    list(GET fields 0 family)
    list(GET fields 1 mode)
    string(APPEND font_entries "{QStringLiteral(\"${family}\").simplified().toCaseFolded(), QStringLiteral(\"${mode}\")},\n")
endforeach()
file(CONFIGURE OUTPUT "${CMAKE_CURRENT_BINARY_DIR}/passage_fonts.inc" CONTENT "@font_entries@" @ONLY)

set(src platforminputcontext)
add_library(keyjayaplatforminputcontextplugin MODULE
    ${src}/fcitx4watcher.cpp ${src}/fcitx4inputcontextproxy.cpp
    ${src}/fcitx4inputcontextproxyimpl.cpp ${src}/fcitx4inputmethodproxy.cpp
    ${src}/hybridinputcontext.cpp ${src}/qfcitxplatforminputcontext.cpp
    ${src}/fcitxcandidatewindow.cpp ${src}/fcitxtheme.cpp ${src}/font.cpp
    ${src}/qtkey.cpp ${src}/main.cpp)
set_target_properties(keyjayaplatforminputcontextplugin PROPERTIES
    AUTOMOC ON
    LIBRARY_OUTPUT_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/plugins/platforminputcontexts")
target_include_directories(keyjayaplatforminputcontextplugin PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/${src}" "${CMAKE_CURRENT_BINARY_DIR}")
target_compile_definitions(keyjayaplatforminputcontextplugin PRIVATE
    FCITX_PLUGIN_DATA_FILE_PATH="keyjaya.json")
target_compile_features(keyjayaplatforminputcontextplugin PRIVATE cxx_std_20)
target_link_libraries(keyjayaplatforminputcontextplugin PRIVATE
    keyjaya_dictionary Fcitx5::Utils PkgConfig::KEYJAYA_QT_JSON PkgConfig::KEYJAYA_QT_GLIB
    Qt6::Core Qt6::Gui Qt6::GuiPrivate Qt6::DBus Qt6::Widgets
    Fcitx5Qt6::DBusAddons PkgConfig::KEYJAYA_XKB)
if(TARGET PkgConfig::KEYJAYA_XCB)
    target_link_libraries(keyjayaplatforminputcontextplugin PRIVATE PkgConfig::KEYJAYA_XCB)
    target_compile_definitions(keyjayaplatforminputcontextplugin PRIVATE ENABLE_X11)
endif()

# Retain upstream's candidate window handling when the matching Qt Wayland
# private headers are available. The text input/undo protocol is independent.
find_package(Qt6WaylandClient QUIET)
find_package(Qt6WaylandClientPrivate QUIET)
find_package(Qt6WaylandGlobalPrivate QUIET)
if(TARGET Qt6::WaylandClient AND TARGET Qt6::WaylandClientPrivate AND TARGET Qt6::WaylandGlobalPrivate)
    target_link_libraries(keyjayaplatforminputcontextplugin PRIVATE
        Qt6::WaylandClient Qt6::WaylandClientPrivate Qt6::WaylandGlobalPrivate)
    target_compile_definitions(keyjayaplatforminputcontextplugin PRIVATE FCITX_ENABLE_QT6_WAYLAND_WORKAROUND)
endif()

# Qt exports its plugin directory relative to the Qt prefix. Keep the install
# relocatable so cmake --install --prefix and DESTDIR never modify system Qt.
install(TARGETS keyjayaplatforminputcontextplugin
    LIBRARY DESTINATION "${QT6_INSTALL_PLUGINS}/platforminputcontexts")
install(FILES PROVENANCE.md LICENSE.fcitx5-qt GPL-2.0-or-later.txt
    DESTINATION "${CMAKE_INSTALL_DATADIR}/licenses/keyjaya/qt")

if(BUILD_TESTING)
    add_executable(keyjaya_qt_longcommit_test longcommit_test.cpp)
    target_link_libraries(keyjaya_qt_longcommit_test PRIVATE Qt6::Core Qt6::Gui)
    add_test(NAME keyjaya.qt_longcommit COMMAND keyjaya_qt_longcommit_test)
endif()

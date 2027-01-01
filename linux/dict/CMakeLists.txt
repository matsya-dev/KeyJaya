find_package(PkgConfig REQUIRED)
pkg_check_modules(GLIB REQUIRED IMPORTED_TARGET glib-2.0)

add_subdirectory(triggers)
add_library(keyjaya_dictionary STATIC dictionary.cpp passage_encoding.cpp passage_words.cpp)
set_target_properties(keyjaya_dictionary PROPERTIES POSITION_INDEPENDENT_CODE ON)
target_compile_features(keyjaya_dictionary PUBLIC cxx_std_20)
target_compile_options(keyjaya_dictionary PRIVATE -Wall -Wextra -Wpedantic)
target_link_libraries(keyjaya_dictionary PUBLIC keyjaya_triggers PRIVATE PkgConfig::GLIB)
target_include_directories(keyjaya_dictionary PUBLIC "${CMAKE_CURRENT_SOURCE_DIR}")

if(BUILD_TESTING)
    add_executable(keyjaya_dictionary_test dictionary_test.cpp)
    target_link_libraries(keyjaya_dictionary_test PRIVATE keyjaya_dictionary)
    add_test(NAME keyjaya.dictionary COMMAND keyjaya_dictionary_test "${PROJECT_SOURCE_DIR}/data/upstream")
    find_package(Python3 REQUIRED COMPONENTS Interpreter)
    add_test(NAME keyjaya.abbreviation_data COMMAND "${Python3_EXECUTABLE}"
        "${CMAKE_CURRENT_SOURCE_DIR}/generate-abbreviations.py" --check)
    add_executable(keyjaya_scripture_test scripture_test.cpp)
    target_link_libraries(keyjaya_scripture_test PRIVATE keyjaya_dictionary PkgConfig::GLIB PkgConfig::LOOKUP_JSON)
    add_test(NAME keyjaya.scripture_reader COMMAND keyjaya_scripture_test "${PROJECT_SOURCE_DIR}/data/upstream")
    add_test(NAME keyjaya.index COMMAND "${Python3_EXECUTABLE}"
        "${CMAKE_CURRENT_SOURCE_DIR}/test_index.py" $<TARGET_FILE:keyjaya_dictionary_test>)
endif()

include(GNUInstallDirs)
install(FILES SHORT-TRIGGERS.md DESTINATION "${CMAKE_INSTALL_DATADIR}/doc/keyjaya/dict")

pkg_check_modules(LOOKUP_JSON REQUIRED IMPORTED_TARGET json-c)
add_executable(keyjaya-word-lookup word_lookup.cpp)
target_link_libraries(keyjaya-word-lookup PRIVATE keyjaya_dictionary PkgConfig::GLIB PkgConfig::LOOKUP_JSON)
target_compile_definitions(keyjaya-word-lookup PRIVATE KEYJAYA_INSTALLED_DATA="${CMAKE_INSTALL_FULL_DATADIR}/fcitx5/keyjaya")
install(TARGETS keyjaya-word-lookup RUNTIME DESTINATION "${CMAKE_INSTALL_LIBDIR}/keyjaya")

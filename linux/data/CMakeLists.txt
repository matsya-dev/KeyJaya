include(GNUInstallDirs)

# The bytes in each enabled offset index must match their upstream data files.
# Validate the vendored inputs before installing or testing a new build.
file(READ "${CMAKE_CURRENT_SOURCE_DIR}/upstream-manifest.json" manifest)
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS upstream-manifest.json)
set(keyjaya_data conversion.dat conversion.idx cycle.dat cycle.idx
        sanskrit-morphology.dat sanskrit-morphology.idx common-aliases.tsv english.hash
        english-corrections.dat english-corrections.idx contractions.hash bbt-roman-names.tsv book-compounds.tsv
        scripture.dat scripture.idx)
foreach(name IN LISTS keyjaya_data)
    set(path "${CMAKE_CURRENT_SOURCE_DIR}/upstream/${name}")
    set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${path}")
    string(JSON expected GET "${manifest}" files "data/${name}")
    file(SHA256 "${path}" actual)
    if(NOT "${actual}" STREQUAL "${expected}")
        message(FATAL_ERROR "Upstream dictionary checksum mismatch for ${name}")
    endif()
    install(FILES "${path}" DESTINATION "${CMAKE_INSTALL_DATADIR}/fcitx5/keyjaya")
endforeach()
install(DIRECTORY notices/ DESTINATION "${CMAKE_INSTALL_DATADIR}/doc/keyjaya/upstream")
install(FILES PROVENANCE.md upstream-manifest.json DESTINATION "${CMAKE_INSTALL_DATADIR}/doc/keyjaya")

include(GNUInstallDirs)
# Chromium can retain an unpacked extension's previous worker at the same URL.
# Give each distinct worker its own URL, including for same-version rebuilds.
set(bundle "${CMAKE_BINARY_DIR}/word-direct-extension")
file(SHA256 "${CMAKE_CURRENT_SOURCE_DIR}/worker.js" worker_digest)
set(worker_name "worker-${worker_digest}.js")
configure_file(worker.js "${bundle}/${worker_name}" COPYONLY)
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS manifest.json)
file(READ "${CMAKE_CURRENT_SOURCE_DIR}/manifest.json" manifest)
string(JSON manifest SET "${manifest}" background service_worker "\"${worker_name}\"")
file(CONFIGURE OUTPUT "${bundle}/manifest.json" CONTENT "${manifest}\n" @ONLY)
install(FILES "${bundle}/manifest.json" "${bundle}/${worker_name}"
        DESTINATION "${CMAKE_INSTALL_DATADIR}/keyjaya/word-direct")

set(direct_files shortcuts.js passage.css passage.js content.js diagnostics.html diagnostics.js
    ../word-addin/encoding-data.js ../word-addin/encoding.js)
foreach(file IN LISTS direct_files)
    get_filename_component(name "${file}" NAME)
    configure_file("${file}" "${CMAKE_BINARY_DIR}/word-direct-extension/${name}" COPYONLY)
    install(FILES "${CMAKE_CURRENT_SOURCE_DIR}/${file}"
            DESTINATION "${CMAKE_INSTALL_DATADIR}/keyjaya/word-direct")
endforeach()

find_package(Python3 REQUIRED COMPONENTS Interpreter)
set(completions "${CMAKE_BINARY_DIR}/word-direct-extension/corrections-data.js")
add_custom_command(OUTPUT "${completions}"
    COMMAND "${Python3_EXECUTABLE}" "${PROJECT_SOURCE_DIR}/dict/generate-corrections.py" "${completions}"
    DEPENDS ../dict/generate-corrections.py ../data/upstream/english-corrections.idx
            ../data/upstream/english-corrections.dat ../data/upstream/contractions.hash
    VERBATIM)
add_custom_target(keyjaya-word-completions ALL DEPENDS "${completions}")
install(FILES "${completions}" DESTINATION "${CMAKE_INSTALL_DATADIR}/keyjaya/word-direct")

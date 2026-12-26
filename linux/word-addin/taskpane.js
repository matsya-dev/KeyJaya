/* global Office, Word, KeyJayaWord, KeyJayaEncoding */
"use strict";
const app = KeyJayaWord.controller({run: fn => Word.run(fn), encoding: KeyJayaEncoding, plainMode: async () => {
    const response = await fetch("/plain-mode", {method:"POST", headers:{"Content-Type":"application/json"},
        credentials:"omit", body:"{}", signal:AbortSignal.timeout(4000)});
    if (!response.ok) throw new Error("Could not read the KeyJaya encoding setting.");
    return await response.json() === true;
}, personalTrigger: async token => {
    const response = await fetch("/personal-trigger", {method:"POST", headers:{"Content-Type":"application/json"},
        credentials:"omit", body:JSON.stringify({token}), signal:AbortSignal.timeout(4000)});
    if (!response.ok) throw new Error("Could not read personal short triggers.");
    return response.json();
}, lookup: async token => {
    if (!/^[\p{L}][\p{L}\p{M}]*$/u.test(token)) return [];
    const response = await fetch("/lookup", {method:"POST", headers:{"Content-Type":"application/json"},
        credentials:"omit", body:JSON.stringify({token}), signal:AbortSignal.timeout(4000)});
    if (!response.ok) throw new Error("The local KeyJaya dictionary is unavailable.");
    return response.json();
}});
async function perform(kind) {
    try { document.getElementById("status").textContent = await app.act(kind); }
    catch (e) {
        document.getElementById("status").textContent = e instanceof Error && !e.code
            ? e.message : "Word could not complete this command. Check the selection and try again.";
    }
}
if (typeof Office !== "undefined") {
    Office.onReady(info => {
        if (info.host !== Office.HostType.Word || !Office.context.requirements.isSetSupported("WordApi", "1.3")) return;
        for (const kind of ["word","letter","font"]) {
            const el = document.getElementById(kind); el.disabled = false; el.onclick = () => perform(kind);
        }
        if (Office.actions) {
            Office.actions.associate("ConvertWord", () => perform("word"));
            Office.actions.associate("CycleLetter", () => perform("letter"));
        }
        perform("font");
    });
}

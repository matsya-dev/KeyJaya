// Deterministically exercise the active addon on the private test bus even
// when this Chromium release does not forward its keys through Wayland IME.
#include <gio/gio.h>
#include <stdio.h>
#include <string.h>
static GDBusConnection *bus;
static GVariant *call(const char *path,const char *iface,const char *method,GVariant *parameters){
    GError *error=NULL;
    GVariant *r=g_dbus_connection_call_sync(bus,"org.freedesktop.portal.Fcitx",path,iface,method,
                          parameters,NULL,G_DBUS_CALL_FLAGS_NONE,1500,NULL,&error);
    if(!r){g_printerr("Fcitx fixture %s: %s\n",method,error->message);exit(1);}
    return r;
}
int main(int argc,char **argv){
    const char *dir=g_getenv("XDG_RUNTIME_DIR");
    if(argc!=3 || !dir || !strstr(dir,"/keyjaya-direct-")) return 2;
    bus=g_bus_get_sync(G_BUS_TYPE_SESSION,NULL,NULL);
    if(!bus) return 2;
    GVariantBuilder opts; g_variant_builder_init(&opts,G_VARIANT_TYPE("a(ss)"));
    g_variant_builder_add(&opts,"(ss)","program",argv[1]);
    g_variant_builder_add(&opts,"(ss)","display","word-test:");
    GVariant *created=call("/org/freedesktop/portal/inputmethod","org.fcitx.Fcitx.InputMethod1","CreateInputContext",
                            g_variant_new("(a(ss))",&opts));
    gchar *path;g_variant_get_child(created,0,"o",&path);g_variant_unref(created);
    const char *ic="org.fcitx.Fcitx.InputContext1";
    g_variant_unref(call(path,ic,"SetCapability",g_variant_new("(t)",(guint64)64)));
    g_variant_unref(call(path,ic,"FocusIn",NULL));
    int pass=1;
    for(int word=0;word<2;++word){
        const char *input=word?"(K).":"(s).";
        const char *expected=word?"Kṛṣṇa":"ṣ"; int commits=0,deletes=0;
        g_variant_unref(call(path,ic,"SetSurroundingText",g_variant_new("(suu)",input,2U,2U)));
        for(int release=0;release<=1;release++){
            GVariant *batch=call(path,ic,"ProcessKeyEventBatch",g_variant_new("(uuubu)",
                word?0xffe3U:0x60U,word?37U:49U,word&&release?4U:0U,release,1U+release));
            GVariant *evs=g_variant_get_child_value(batch,0);
            for(gsize i=0;i<g_variant_n_children(evs);i++){
                GVariant *row=g_variant_get_child_value(evs,i),*payload; guint32 t;
                g_variant_get(row,"(uv)",&t,&payload);
                if(t==0){const char *s=g_variant_get_string(payload,NULL); commits++; if(strcmp(s,expected))pass=0;}
                if(t==3) deletes++;
                g_variant_unref(payload);g_variant_unref(row);
            }
            g_variant_unref(evs);g_variant_unref(batch);
        }
        const int want=!strcmp(argv[2],"native");
        if(commits!=want || deletes!=want){pass=0;
            g_printerr("Fcitx fixture %s/%s word=%d commits=%d deletes=%d\n",argv[1],argv[2],word,commits,deletes);}
    }
    g_variant_unref(call(path,ic,"DestroyIC",NULL)); g_free(path); g_object_unref(bus);return pass?0:1;
}

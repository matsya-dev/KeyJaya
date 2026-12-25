// Generate actual US evdev keycodes on the private Sway seat. wtype maps each
// keysym onto a scratch code, which cannot distinguish the two Ctrl keys in Blink.
// Wire signatures from virtual-keyboard-unstable-v1, version 1.
#define _GNU_SOURCE
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>
#include <wayland-client.h>
#include <xkbcommon/xkbcommon.h>

static const struct wl_message keys[] = {
    {"keymap","uhu",NULL},{"key","uuu",NULL},{"modifiers","uuuu",NULL},{"destroy","",NULL}
};
static const struct wl_interface vk = {"zwp_virtual_keyboard_v1",1,4,keys,0,NULL};
static const struct wl_interface *create_arguments[] = {&wl_seat_interface,&vk};
static const struct wl_message managers[] = {{"create_virtual_keyboard","on",create_arguments}};
static const struct wl_interface vkm = {"zwp_virtual_keyboard_manager_v1",1,1,managers,0,NULL};
// wlr-virtual-pointer-unstable-v1 requests used on this private seat.
static const struct wl_message ptr_requests[]={
    {"motion","uff",NULL},{"motion_absolute","uuuuu",NULL},{"button","uuu",NULL},{"axis","uuf",NULL},
    {"frame","",NULL},{"axis_source","u",NULL},{"axis_stop","uu",NULL},{"axis_discrete","uufi",NULL},{"destroy","",NULL}
};
static const struct wl_interface vp={"zwlr_virtual_pointer_v1",1,9,ptr_requests,0,NULL};
static const struct wl_interface *ptr_args[]={&wl_seat_interface,&vp};
static const struct wl_message ptr_mgr_requests[]={{"create_virtual_pointer","?on",ptr_args},{"destroy","",NULL}};
static const struct wl_interface vpm={"zwlr_virtual_pointer_manager_v1",1,2,ptr_mgr_requests,0,NULL};
static struct wl_proxy *manager,*ptr_manager;
static struct wl_seat *seat;
static void add(void *unused,struct wl_registry *registry,uint32_t id,const char *type,uint32_t ver) {
    (void)unused; (void)ver;
    if (!strcmp(type,vkm.name)) manager=wl_registry_bind(registry,id,&vkm,1);
    else if (!strcmp(type,vpm.name)) ptr_manager=wl_registry_bind(registry,id,&vpm,1);
    else if (!strcmp(type,"wl_seat")) seat=wl_registry_bind(registry,id,&wl_seat_interface,1);
}
static void remove_id(void *a,struct wl_registry *b,uint32_t c){(void)a;(void)b;(void)c;}

int main(void){
    const char *r=getenv("XDG_RUNTIME_DIR"), *socket=getenv("WAYLAND_DISPLAY");
    if (!r || !strstr(r,"/keyjaya-direct-") || !socket || strncmp(socket,"wayland-",8) || strchr(socket,'/')) return 2;
    struct wl_display *d=wl_display_connect(NULL); assert(d);
    static const struct wl_registry_listener reg_ops={add,remove_id};
    struct wl_registry *registry=wl_display_get_registry(d);
    wl_registry_add_listener(registry,&reg_ops,NULL); assert(wl_display_roundtrip(d)>=0);
    assert(seat && manager && ptr_manager);
    struct wl_proxy *pointer=wl_proxy_marshal_constructor(ptr_manager,0,&vp,seat,NULL); assert(pointer);
    struct wl_proxy *keyboard=wl_proxy_marshal_constructor(manager,0,&vk,seat,NULL); assert(keyboard);
    struct xkb_context *ctx=xkb_context_new(0);
    struct xkb_rule_names names={.layout="us"};
    struct xkb_keymap *map=xkb_keymap_new_from_names(ctx,&names,0); assert(map);
    struct xkb_state *st=xkb_state_new(map); assert(st);
    char *desc=xkb_keymap_get_as_string(map,XKB_KEYMAP_FORMAT_TEXT_V1);
    size_t n=strlen(desc)+1; int fd=memfd_create("us-keymap",MFD_CLOEXEC);
    assert(fd>=0 && write(fd,desc,n)==(ssize_t)n);
    wl_proxy_marshal(keyboard,0,WL_KEYBOARD_KEYMAP_FORMAT_XKB_V1,fd,(uint32_t)n);
    assert(wl_display_roundtrip(d)>=0);close(fd);free(desc);
    puts("READY");fflush(stdout);
    char line[80];
    while(fgets(line,sizeof line,stdin)){
        unsigned code, down;
        struct timespec t; clock_gettime(CLOCK_MONOTONIC,&t);
        uint32_t now=(uint32_t)((uint64_t)t.tv_sec*1000+t.tv_nsec/1000000);
        unsigned px,py;
        if(sscanf(line,"click %u %u",&px,&py)==2) {
            if(px>=1024 || py>=768) return 2;
            wl_proxy_marshal(pointer,1,now,px,py,1024U,768U);wl_proxy_marshal(pointer,4);
            wl_proxy_marshal(pointer,2,now,0x110U,1U);wl_proxy_marshal(pointer,4);
            wl_proxy_marshal(pointer,2,now,0x110U,0U);wl_proxy_marshal(pointer,4);
            assert(wl_display_roundtrip(d)>=0);puts("OK");fflush(stdout);continue;
        }
        if(sscanf(line,"%u %u",&code,&down)!=2 || code>255 || down>1) return 2;
        wl_proxy_marshal(keyboard,1,now,(uint32_t)code,(uint32_t)down);
        xkb_state_update_key(st,code+8,down?XKB_KEY_DOWN:XKB_KEY_UP);
        wl_proxy_marshal(keyboard,2,xkb_state_serialize_mods(st,XKB_STATE_MODS_DEPRESSED),
                xkb_state_serialize_mods(st,XKB_STATE_MODS_LATCHED),
                xkb_state_serialize_mods(st,XKB_STATE_MODS_LOCKED),
                xkb_state_serialize_layout(st,XKB_STATE_LAYOUT_EFFECTIVE));
        assert(wl_display_roundtrip(d)>=0);puts("OK");fflush(stdout);
    }
    wl_proxy_marshal(pointer,8);wl_proxy_marshal(keyboard,3);wl_display_flush(d);wl_display_disconnect(d);
    xkb_state_unref(st);xkb_keymap_unref(map);xkb_context_unref(ctx);return 0;
}

// Keep Ghostty's GTK input method and identify the surface receiving each key.
#include <gtk/gtkimmodule.h>
#include <glib/gstdio.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <unistd.h>
#include <string.h>

typedef struct {
    GtkIMContext parent;
    GtkIMContext *delegate;
    GWeakRef widget;
} KeyJayaGhostty;
typedef GtkIMContextClass KeyJayaGhosttyClass;
G_DEFINE_DYNAMIC_TYPE(KeyJayaGhostty, keyjaya_ghostty, GTK_TYPE_IM_CONTEXT)

static const char endpoint_key[] = "keyjaya-ghostty-endpoint";
static const char observed_key[] = "keyjaya-ghostty-observed";
static GtkIMContext *delegate(GtkIMContext *im) {
    return ((KeyJayaGhostty *)im)->delegate;
}

static GtkWidget *surface_of(GtkWidget *widget) {
    GType type = g_type_from_name("GhosttySurface");
    return type && widget ? gtk_widget_get_ancestor(widget, type) : NULL;
}

static GtkWidget *focused_surface(void) {
    GApplication *app = g_application_get_default();
    if (!GTK_IS_APPLICATION(app)) return NULL;
    GtkWindow *window = gtk_application_get_active_window(GTK_APPLICATION(app));
    if (!window || !gtk_window_is_active(window)) return NULL;
    GtkWidget *widget = gtk_window_get_focus(window);
    if (!widget || !g_str_equal(G_OBJECT_TYPE_NAME(widget), "GhosttyRenderSurface")) return NULL;
    return surface_of(widget);
}

static void publish(GtkWidget *surface) {
    // Only the GTK main thread for this process publishes its routing link.
    static char *last;
    const char *name = surface ? g_object_get_data(G_OBJECT(surface), endpoint_key) : NULL;
    if (g_strcmp0(last, name) == 0) return;
    g_autofree char *link = g_strdup_printf("%s/keyjaya-ghostty/%d.active", g_get_user_runtime_dir(), getpid());
    if (name) {
        g_autofree char *tmp = g_strconcat(link, ".new", NULL);
        g_unlink(tmp);
        if (symlink(name, tmp) || g_rename(tmp, link)) {
            g_unlink(tmp);
            g_unlink(link);
            g_clear_pointer(&last, g_free);
            return;
        }
    } else {
        g_unlink(link);
    }
    g_free(last);
    last = g_strdup(name);
}

static void register_title(GtkWidget *surface) {
    // A launcher briefly sets a random title on its own terminal, then pops
    // the saved title as soon as the socket acknowledges the association.
    const char prefix[] = "KeyJaya-setup-";
    g_autofree char *title = NULL;
    g_object_get(surface, "title", &title, NULL);
    if (!title || !g_str_has_prefix(title, prefix)) return;
    const char *token = title + sizeof(prefix) - 1;
    if (strlen(token) != 24 || strspn(token, "0123456789abcdef") != 24) return;
    g_autofree char *name = g_strdup_printf("%d-%s.sock", getpid(), token);
    g_autofree char *path = g_build_filename(g_get_user_runtime_dir(), "keyjaya-ghostty", name, NULL);
    struct sockaddr_un address = {.sun_family = AF_UNIX};
    if (g_strlcpy(address.sun_path, path, sizeof(address.sun_path)) >= sizeof(address.sun_path)) return;
    int fd = socket(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
    if (fd < 0) return;
    if (!connect(fd, (struct sockaddr *)&address, sizeof(address)) && send(fd, "G", 1, MSG_NOSIGNAL) == 1) {
        g_object_set_data_full(G_OBJECT(surface), endpoint_key, g_steal_pointer(&name), g_free);
        publish(focused_surface());
    }
    close(fd);
}

static void title_changed(GtkWidget *surface, GParamSpec *property, gpointer data) { register_title(surface); }

static void observe(GtkWidget *widget) {
    GtkWidget *surface = surface_of(widget);
    if (!surface || g_object_get_data(G_OBJECT(surface), observed_key)) return;
    g_object_set_data(G_OBJECT(surface), observed_key, GINT_TO_POINTER(1));
    g_signal_connect(surface, "notify::title", G_CALLBACK(title_changed), NULL);
    register_title(surface);
}

static void mapped(GtkWidget *widget, gpointer data) { observe(widget); }

static void set_widget(GtkIMContext *im, GtkWidget *widget) {
    KeyJayaGhostty *self = (KeyJayaGhostty *)im;
    g_autoptr(GtkWidget) previous = g_weak_ref_get(&self->widget);
    if (previous) g_signal_handlers_disconnect_by_func(previous, G_CALLBACK(mapped), im);
    g_weak_ref_set(&self->widget, widget);
    if (widget) {
        observe(widget);
        // Ghostty may assign the drawing widget before parenting it.
        g_signal_connect_object(widget, "map", G_CALLBACK(mapped), im, 0);
    }
    gtk_im_context_set_client_widget(delegate(im), widget);
}

static gboolean filter(GtkIMContext *im, GdkEvent *event) {
    g_autoptr(GtkWidget) widget = g_weak_ref_get(&((KeyJayaGhostty *)im)->widget);
    GtkWidget *surface = surface_of(widget);
    publish(surface && surface == focused_surface() ? surface : NULL);
    return gtk_im_context_filter_keypress(delegate(im), event);
}

static void focus_in(GtkIMContext *im) { publish(focused_surface()); gtk_im_context_focus_in(delegate(im)); }
static void focus_out(GtkIMContext *im) { publish(NULL); gtk_im_context_focus_out(delegate(im)); }
static void reset(GtkIMContext *im) { gtk_im_context_reset(delegate(im)); }
static void use_preedit(GtkIMContext *im, gboolean use) { gtk_im_context_set_use_preedit(delegate(im), use); }
static void cursor(GtkIMContext *im, GdkRectangle *area) { gtk_im_context_set_cursor_location(delegate(im), area); }
static void preedit(GtkIMContext *im, char **str, PangoAttrList **attrs, int *pos) {
    gtk_im_context_get_preedit_string(delegate(im), str, attrs, pos);
}
static void set_text(GtkIMContext *im, const char *text, int len, int pos, int anchor) {
    gtk_im_context_set_surrounding_with_selection(delegate(im), text, len, pos, anchor);
}
static gboolean get_text(GtkIMContext *im, char **text, int *pos, int *anchor) {
    return gtk_im_context_get_surrounding_with_selection(delegate(im), text, pos, anchor);
}
static void commit(GtkIMContext *child, const char *s, GtkIMContext *im) { g_signal_emit_by_name(im, "commit", s); }
static gboolean retrieve(GtkIMContext *child, GtkIMContext *im) {
    gboolean handled = FALSE; g_signal_emit_by_name(im, "retrieve-surrounding", &handled); return handled;
}
static gboolean delete_text(GtkIMContext *child, int start, int len, GtkIMContext *im) {
    gboolean handled = FALSE; g_signal_emit_by_name(im, "delete-surrounding", start, len, &handled); return handled;
}
static void preedit_start(GtkIMContext *im) { g_signal_emit_by_name(im, "preedit-start"); }
static void preedit_changed(GtkIMContext *im) { g_signal_emit_by_name(im, "preedit-changed"); }
static void preedit_end(GtkIMContext *im) { g_signal_emit_by_name(im, "preedit-end"); }

static void keyjaya_ghostty_init(KeyJayaGhostty *self) {
    g_weak_ref_init(&self->widget, NULL);
    GIOExtensionPoint *point = g_io_extension_point_lookup(GTK_IM_MODULE_EXTENSION_POINT_NAME);
    GIOExtension *fcitx = g_io_extension_point_get_extension_by_name(point, "fcitx");
    self->delegate = fcitx ? g_object_new(g_io_extension_get_type(fcitx), NULL) : gtk_im_context_simple_new();
    g_signal_connect(self->delegate, "commit", G_CALLBACK(commit), self);
    g_signal_connect(self->delegate, "retrieve-surrounding", G_CALLBACK(retrieve), self);
    g_signal_connect(self->delegate, "delete-surrounding", G_CALLBACK(delete_text), self);
    g_signal_connect_swapped(self->delegate, "preedit-start", G_CALLBACK(preedit_start), self);
    g_signal_connect_swapped(self->delegate, "preedit-changed", G_CALLBACK(preedit_changed), self);
    g_signal_connect_swapped(self->delegate, "preedit-end", G_CALLBACK(preedit_end), self);
    g_object_bind_property(self, "input-purpose", self->delegate, "input-purpose", G_BINDING_SYNC_CREATE);
    g_object_bind_property(self, "input-hints", self->delegate, "input-hints", G_BINDING_SYNC_CREATE);
}
static void finalize(GObject *obj) {
    KeyJayaGhostty *self = (KeyJayaGhostty *)obj;
    g_weak_ref_clear(&self->widget);
    g_clear_object(&self->delegate);
    G_OBJECT_CLASS(keyjaya_ghostty_parent_class)->finalize(obj);
}
static void keyjaya_ghostty_class_init(KeyJayaGhosttyClass *klass) {
    G_OBJECT_CLASS(klass)->finalize = finalize;
    klass->set_client_widget = set_widget;
    klass->filter_keypress = filter;
    klass->focus_in = focus_in;
    klass->focus_out = focus_out;
    klass->reset = reset;
    klass->set_use_preedit = use_preedit;
    klass->set_cursor_location = cursor;
    klass->get_preedit_string = preedit;
    klass->set_surrounding_with_selection = set_text;
    klass->get_surrounding_with_selection = get_text;
}
static void keyjaya_ghostty_class_finalize(KeyJayaGhosttyClass *klass) {}
G_MODULE_EXPORT void g_io_module_load(GIOModule *module) {
    keyjaya_ghostty_register_type(G_TYPE_MODULE(module));
    g_io_extension_point_implement(GTK_IM_MODULE_EXTENSION_POINT_NAME, keyjaya_ghostty_get_type(), "keyjaya-ghostty", 0);
}
G_MODULE_EXPORT void g_io_module_unload(GIOModule *module) {}

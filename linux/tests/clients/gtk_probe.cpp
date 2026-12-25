#include "probe_state.hpp"
#include <gtk/gtk.h>
#include <string_view>

struct Probe {
    GtkWindow *window;
    GtkWidget *field;
    ProbeState state;
    bool formatted;
};

static gboolean snapshot(gpointer data) {
    auto &p = *static_cast<Probe *>(data);
    auto *focused = gtk_root_get_focus(GTK_ROOT(p.window));
    const bool inside = focused && (focused == p.field || gtk_widget_is_ancestor(focused, p.field));
    const bool active = inside && gtk_window_is_active(p.window);
    int edit = p.state.takeEditOffset();
    if (GTK_IS_TEXT_VIEW(p.field)) {
        auto *buffer = gtk_text_view_get_buffer(GTK_TEXT_VIEW(p.field));
        GtkTextIter begin, end, caret;
        if (edit >= 0) {
            gtk_text_buffer_get_iter_at_offset(buffer, &begin, edit);
            end = begin;
            gtk_text_iter_forward_char(&end);
            gtk_text_buffer_delete(buffer, &begin, &end);
            gtk_text_buffer_insert(buffer, &begin, "#", 1);
        }
        gtk_text_buffer_get_bounds(buffer, &begin, &end);
        auto *text = gtk_text_buffer_get_text(buffer, &begin, &end, TRUE);
        gtk_text_buffer_get_iter_at_mark(buffer, &caret, gtk_text_buffer_get_insert(buffer));
        char *selected = nullptr;
        if (gtk_text_buffer_get_selection_bounds(buffer, &begin, &end))
            selected = gtk_text_buffer_get_text(buffer, &begin, &end, TRUE);
        std::string italic;
        if (p.formatted) {
            GtkTextIter ch;
            gtk_text_buffer_get_start_iter(buffer, &ch);
            while (!gtk_text_iter_is_end(&ch)) {
                auto *tags = gtk_text_iter_get_tags(&ch);
                PangoStyle style = PANGO_STYLE_NORMAL;
                for (auto *item = tags; item; item = item->next) {
                    gboolean set = FALSE;
                    g_object_get(item->data, "style-set", &set, nullptr);
                    if (set) g_object_get(item->data, "style", &style, nullptr);
                }
                g_slist_free(tags);
                if (style != PANGO_STYLE_NORMAL) {
                    char bytes[6];
                    italic.append(bytes, g_unichar_to_utf8(gtk_text_iter_get_char(&ch), bytes));
                }
                gtk_text_iter_forward_char(&ch);
            }
        }
        p.state.publish(active, text, gtk_text_iter_get_offset(&caret), selected ? selected : "", italic);
        g_free(text);
        g_free(selected);
    } else {
        auto *entry = GTK_EDITABLE(p.field);
        if (edit >= 0) {
            gtk_editable_delete_text(entry, edit, edit+1);
            gtk_editable_insert_text(entry, "#", 1, &edit);
        }
        int begin = 0, end = 0;
        char *selected = nullptr;
        if (gtk_editable_get_selection_bounds(entry, &begin, &end))
            selected = gtk_editable_get_chars(entry, begin, end);
        p.state.publish(active, gtk_editable_get_text(entry), gtk_editable_get_position(entry),
                        selected ? selected : "");
        g_free(selected);
    }
    return G_SOURCE_CONTINUE;
}

static gboolean closeWindow(GtkWindow *, gpointer loop) {
    g_main_loop_quit(static_cast<GMainLoop *>(loop));
    return TRUE;
}

int main(int argc, char **argv) {
    const bool formatted = argc == 3 && std::string_view(argv[2]) == "--formatted";
    const bool multiline = formatted || (argc == 3 && std::string_view(argv[2]) == "--multiline");
    if (argc != 2 && !multiline) return 2;
    gtk_init();
    auto *loop = g_main_loop_new(nullptr, FALSE);
    Probe p{GTK_WINDOW(gtk_window_new()), multiline ? gtk_text_view_new() : gtk_entry_new(),
            ProbeState(argv[1]), formatted};
    if (formatted) {
        auto *buffer = gtk_text_view_get_buffer(GTK_TEXT_VIEW(p.field));
        gtk_text_buffer_set_text(buffer, "See  (note)", -1);
        auto *italic = gtk_text_buffer_create_tag(buffer, "note", "style", PANGO_STYLE_ITALIC, nullptr);
        GtkTextIter start, end;
        gtk_text_buffer_get_iter_at_offset(buffer, &start, 5);
        gtk_text_buffer_get_end_iter(buffer, &end);
        gtk_text_buffer_apply_tag(buffer, italic, &start, &end);
        gtk_text_buffer_get_iter_at_offset(buffer, &start, 4);
        gtk_text_buffer_place_cursor(buffer, &start);
    }
    gtk_window_set_title(p.window, "KeyJaya GTK probe");
    gtk_window_set_default_size(p.window, 520, multiline ? 220 : 100);
    gtk_window_set_child(p.window, p.field);
    gtk_window_set_focus(p.window, p.field);
    g_signal_connect(p.window, "close-request", G_CALLBACK(closeWindow), loop);
    gtk_window_present(p.window);
    const auto timer = g_timeout_add(20, snapshot, &p);
    g_main_loop_run(loop);
    g_source_remove(timer);
    gtk_window_destroy(p.window);
    g_main_loop_unref(loop);
    return 0;
}

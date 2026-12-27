// The note editor: TipTap, storing Markdown.
//
// The backend keeps a note's body as plain text and merges edits by line, so the
// editor reads and writes Markdown rather than HTML. Headings, lists, quotes and
// code survive a round trip, and the line diff still works on what is stored.
import { useEffect, useRef } from "react";
import { EditorContent, useEditor } from "@tiptap/react";
import StarterKit from "@tiptap/starter-kit";
import { Markdown } from "@tiptap/markdown";
import Placeholder from "@tiptap/extension-placeholder";
import {
  Bold,
  Code,
  Heading2,
  Italic,
  List,
  ListOrdered,
  Quote,
  Redo2,
  Strikethrough,
  Undo2,
} from "lucide-react";

type Props = {
  /** Identifies the note: switching it replaces the content. */
  noteId: string;
  markdown: string;
  editable: boolean;
  onChange: (markdown: string) => void;
  /** Bumped when the server merged in text the editor should show. */
  externalRevision?: number;
};

function ToolButton({
  label,
  active,
  disabled,
  onClick,
  children,
}: {
  label: string;
  active?: boolean;
  disabled?: boolean;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      className={active ? "tool-btn active" : "tool-btn"}
      aria-label={label}
      title={label}
      aria-pressed={active}
      disabled={disabled}
      // Keep the selection in the editor when a toolbar button is pressed.
      onMouseDown={(event) => event.preventDefault()}
      onClick={onClick}
    >
      {children}
    </button>
  );
}

export default function NoteEditor({ noteId, markdown, editable, onChange, externalRevision = 0 }: Props) {
  const lastEmitted = useRef(markdown);

  const editor = useEditor({
    extensions: [
      StarterKit,
      Markdown,
      Placeholder.configure({ placeholder: "Start writing…" }),
    ],
    content: markdown,
    contentType: "markdown",
    editable,
    // The toolbar shows what is active at the cursor, so it must redraw on every
    // transaction; TipTap 3 does not do that by default.
    shouldRerenderOnTransaction: true,
    editorProps: {
      attributes: {
        role: "textbox",
        "aria-multiline": "true",
        "aria-label": "Note body",
        class: "note-prose",
      },
    },
    onUpdate: ({ editor: instance }) => {
      const next = instance.getMarkdown();
      lastEmitted.current = next;
      onChange(next);
    },
  });

  // A different note, or text merged in by the server, replaces the content.
  useEffect(() => {
    if (!editor) return;
    if (markdown !== lastEmitted.current) {
      editor.commands.setContent(markdown, { contentType: "markdown", emitUpdate: false });
      lastEmitted.current = markdown;
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [noteId, externalRevision]);

  useEffect(() => {
    editor?.setEditable(editable);
  }, [editor, editable]);

  if (!editor) return <p className="muted">Loading editor…</p>;

  return (
    <div className="note-editor-surface">
      {editable ? (
        <div className="note-toolbar" role="toolbar" aria-label="Formatting">
          <ToolButton label="Bold" active={editor.isActive("bold")} onClick={() => editor.chain().focus().toggleBold().run()}>
            <Bold size={15} strokeWidth={1.5} />
          </ToolButton>
          <ToolButton label="Italic" active={editor.isActive("italic")} onClick={() => editor.chain().focus().toggleItalic().run()}>
            <Italic size={15} strokeWidth={1.5} />
          </ToolButton>
          <ToolButton label="Strikethrough" active={editor.isActive("strike")} onClick={() => editor.chain().focus().toggleStrike().run()}>
            <Strikethrough size={15} strokeWidth={1.5} />
          </ToolButton>
          <span className="tool-sep" aria-hidden="true" />
          <ToolButton label="Heading" active={editor.isActive("heading", { level: 2 })} onClick={() => editor.chain().focus().toggleHeading({ level: 2 }).run()}>
            <Heading2 size={15} strokeWidth={1.5} />
          </ToolButton>
          <ToolButton label="Bulleted list" active={editor.isActive("bulletList")} onClick={() => editor.chain().focus().toggleBulletList().run()}>
            <List size={15} strokeWidth={1.5} />
          </ToolButton>
          <ToolButton label="Numbered list" active={editor.isActive("orderedList")} onClick={() => editor.chain().focus().toggleOrderedList().run()}>
            <ListOrdered size={15} strokeWidth={1.5} />
          </ToolButton>
          <ToolButton label="Quote" active={editor.isActive("blockquote")} onClick={() => editor.chain().focus().toggleBlockquote().run()}>
            <Quote size={15} strokeWidth={1.5} />
          </ToolButton>
          <ToolButton label="Code" active={editor.isActive("code")} onClick={() => editor.chain().focus().toggleCode().run()}>
            <Code size={15} strokeWidth={1.5} />
          </ToolButton>
          <span className="tool-sep" aria-hidden="true" />
          <ToolButton label="Undo" disabled={!editor.can().undo()} onClick={() => editor.chain().focus().undo().run()}>
            <Undo2 size={15} strokeWidth={1.5} />
          </ToolButton>
          <ToolButton label="Redo" disabled={!editor.can().redo()} onClick={() => editor.chain().focus().redo().run()}>
            <Redo2 size={15} strokeWidth={1.5} />
          </ToolButton>
        </div>
      ) : null}
      <EditorContent editor={editor} />
    </div>
  );
}

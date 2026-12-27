// Keep a scrolling region pinned to the bottom while new content arrives, but
// only when the reader is already at the bottom. Scrolling up to read history
// must not be yanked back by an incoming token.
import { useCallback, useEffect, useRef, useState } from "react";

export function usePinnedToBottom<T extends HTMLElement>(deps: unknown[]) {
  const ref = useRef<T | null>(null);
  const [pinned, setPinned] = useState(true);
  const [unseen, setUnseen] = useState(0);

  const isAtBottom = useCallback((element: T) => {
    // 24 px of slack absorbs sub-pixel layout and the last line's descender.
    return element.scrollHeight - element.scrollTop - element.clientHeight < 24;
  }, []);

  const onScroll = useCallback(() => {
    const element = ref.current;
    if (!element) return;
    const atBottom = isAtBottom(element);
    setPinned(atBottom);
    if (atBottom) setUnseen(0);
  }, [isAtBottom]);

  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    if (pinned) {
      element.scrollTop = element.scrollHeight;
    } else {
      // New content arrived while the reader was above the bottom.
      setUnseen((count) => count + 1);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);

  const scrollToBottom = useCallback(() => {
    const element = ref.current;
    if (!element) return;
    element.scrollTo({ top: element.scrollHeight, behavior: "smooth" });
    setPinned(true);
    setUnseen(0);
  }, []);

  return { ref, onScroll, pinned, unseen, scrollToBottom };
}

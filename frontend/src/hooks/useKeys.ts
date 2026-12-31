import { useRef } from "react";

/**
 * React keys for a list whose items have no identity of their own.
 *
 * With the position as key, removing an item would hand its state, such as text that is not a
 * valid number, to the item that moves up. Call `remove` and `move` together with the change.
 */
export function useKeys(length: number) {
  const next = useRef(0);
  const keys = useRef<number[]>([]);
  while (keys.current.length < length) keys.current.push(next.current++);
  keys.current.length = length;
  return {
    keys: keys.current,
    remove: (index: number) => {
      keys.current = keys.current.filter((_, i) => i !== index);
    },
    move: (from: number, to: number) => {
      const order = [...keys.current];
      order.splice(to, 0, ...order.splice(from, 1));
      keys.current = order;
    },
  };
}

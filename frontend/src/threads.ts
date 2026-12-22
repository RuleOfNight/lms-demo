import type { Turn } from "./Chat";

export type Thread<T> = {
  id: string;
  owner: string;
  title: string;
  updated: number;
  provider: string;
  turns: Turn[];
  context?: { token: string; label: string };
  result?: T;
};

export function newThreadId() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) =>
    byte.toString(16).padStart(2, "0"),
  ).join("");
}

let connection: Promise<IDBDatabase> | undefined;
function database() {
  return (connection ??= new Promise((resolve, reject) => {
    const request = indexedDB.open("lms-ai-chat", 1);
    request.onupgradeneeded = () => {
      request.result
        .createObjectStore("threads", { keyPath: "id" })
        .createIndex("owner", "owner");
    };
    request.onerror = () => reject(request.error);
    request.onsuccess = () => resolve(request.result);
  }));
}
async function transact<T>(
  mode: IDBTransactionMode,
  run: (store: IDBObjectStore) => IDBRequest<T>,
) {
  const db = await database();
  return new Promise<T>((resolve, reject) => {
    const tx = db.transaction("threads", mode);
    const request = run(tx.objectStore("threads"));
    tx.oncomplete = () => resolve(request.result);
    tx.onabort = () => reject(tx.error);
  });
}
export const loadThreads = (owner: string) =>
  transact("readonly", (store) => store.index("owner").getAll(owner));
export const saveThread = (thread: Thread<unknown>) =>
  transact("readwrite", (store) => store.put(thread));
export const deleteThread = (id: string) =>
  transact("readwrite", (store) => store.delete(id));

export function rememberOpen(owner: string, id: string) {
  try {
    sessionStorage.setItem("lms.open." + owner, id);
  } catch {
    /* Browsing without session storage is supported. */
  }
}
export function lastOpen(owner: string) {
  try {
    return sessionStorage.getItem("lms.open." + owner);
  } catch {
    return null;
  }
}

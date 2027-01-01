/* Offline cache for lessons and courses using IndexedDB. Real data only — nothing is faked. */

const DB_NAME = 'learnsphere-offline'
const STORE = 'lessons'
const COURSE_STORE = 'courses'

function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    if (!('indexedDB' in window)) {
      reject(new Error('IndexedDB is not available in this browser.'))
      return
    }
    const req = indexedDB.open(DB_NAME, 1)
    req.onupgradeneeded = () => {
      const db = req.result
      if (!db.objectStoreNames.contains(STORE)) db.createObjectStore(STORE, { keyPath: 'id' })
      if (!db.objectStoreNames.contains(COURSE_STORE)) db.createObjectStore(COURSE_STORE, { keyPath: 'id' })
    }
    req.onsuccess = () => resolve(req.result)
    req.onerror = () => reject(req.error || new Error('Could not open offline storage.'))
  })
}

async function put(store: string, value: any): Promise<void> {
  const db = await openDb()
  await new Promise<void>((resolve, reject) => {
    const tx = db.transaction(store, 'readwrite')
    tx.objectStore(store).put(value)
    tx.oncomplete = () => resolve()
    tx.onerror = () => reject(tx.error || new Error('Could not save offline copy.'))
  })
  db.close()
}

async function get(store: string, id: string): Promise<any | null> {
  const db = await openDb()
  const value = await new Promise<any | null>((resolve, reject) => {
    const tx = db.transaction(store, 'readonly')
    const req = tx.objectStore(store).get(id)
    req.onsuccess = () => resolve(req.result ?? null)
    req.onerror = () => reject(req.error || new Error('Could not read offline copy.'))
  })
  db.close()
  return value
}

async function del(store: string, id: string): Promise<void> {
  const db = await openDb()
  await new Promise<void>((resolve, reject) => {
    const tx = db.transaction(store, 'readwrite')
    tx.objectStore(store).delete(id)
    tx.oncomplete = () => resolve()
    tx.onerror = () => reject(tx.error || new Error('Could not remove offline copy.'))
  })
  db.close()
}

async function all(store: string): Promise<any[]> {
  const db = await openDb()
  const value = await new Promise<any[]>((resolve, reject) => {
    const tx = db.transaction(store, 'readonly')
    const req = tx.objectStore(store).getAll()
    req.onsuccess = () => resolve(req.result || [])
    req.onerror = () => reject(req.error || new Error('Could not read offline storage.'))
  })
  db.close()
  return value
}

export const offline = {
  saveLesson: (data: any) => put(STORE, { id: data.id, data, saved_at: new Date().toISOString() }),
  getLesson: (id: string) => get(STORE, id).then((row) => row?.data ?? null),
  removeLesson: (id: string) => del(STORE, id),
  saveCourse: (data: any) => put(COURSE_STORE, { id: data.id, data, saved_at: new Date().toISOString() }),
  getCourse: (id: string) => get(COURSE_STORE, id).then((row) => row?.data ?? null),
  removeCourse: (id: string) => del(COURSE_STORE, id),
  listLessons: () => all(STORE),
  listCourses: () => all(COURSE_STORE),
}

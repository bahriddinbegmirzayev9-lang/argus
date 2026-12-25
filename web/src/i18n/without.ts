import type { Language } from '../state/settings'
import type { Dictionary } from './en'

type Some<T> = T extends (...given: never[]) => unknown ? T : T extends string ? string : T extends object ? { [K in keyof T]?: Some<T[K]> } : T

/** The sentences that speak of the Learning Center, skills or Creator Mode, for a Argus that has none of them. */
export const WITHOUT: Record<Language, Some<Dictionary>> = {
  en: {
    errors: {
      creator_only: 'Unlock the permissions first, in the section Security.',
      file_too_large: 'This file is too large. A message takes files of up to 32 MB.',
    },
    security: { more: 'To give Argus more, unlock the permissions first. Taking something away is always possible.' },
    recall: { switchHint: 'When this is off, Argus neither recalls anything about you here nor learns anything new.' },
    creator: {
      on: 'Permissions unlocked',
      isOff: 'Permissions are locked',
      offHint: 'Unlock them to give Argus more. They are locked again after 15 minutes without a change, and when this page is reloaded.',
      turnOn: 'Unlock',
      turnOff: 'Lock',
      lock: 'Protect with a passphrase',
      lockHint: 'With a passphrase, others who use this browser cannot unlock the permissions. It does not stop someone who can read your files.',
      locked: 'A passphrase is needed to unlock.',
      unlocked: 'Anyone who uses this browser can unlock the permissions.',
      actors: { creator: 'You' },
      actions: { mode_on: 'Permissions unlocked', mode_off: 'Permissions locked' },
    },
    data: {
      dailyHint: (n: number) => `The last ${n} are kept. They hold conversations, files, memories and the journal, but never your API key.`,
      restoreMode: 'This also changes the permissions, so they have to be unlocked first.',
      exportHint: 'Conversations, files, memories and the journal, in formats that other programs can read.',
    },
  },
  uz: {
    errors: {
      creator_only: 'Avval Xavfsizlik boʻlimida ruxsatlar qulfini oching.',
      file_too_large: 'Bu fayl juda katta. Xabarga 32 MB gacha fayl biriktiriladi.',
    },
    security: { more: 'Argusga koʻproq ruxsat berish uchun avval ruxsatlar qulfini oching. Ruxsatni kamaytirish esa doim mumkin.' },
    recall: { switchHint: 'Oʻchirilsa, Argus bu yerda siz haqingizda hech narsa eslamaydi va yangi narsa oʻrganmaydi.' },
    creator: {
      on: 'Ruxsatlar qulfi ochiq',
      isOff: 'Ruxsatlar qulflangan',
      offHint: 'Argusga koʻproq ruxsat berish uchun qulfni oching. 15 daqiqa hech narsa oʻzgartirilmasa yoki sahifa yangilansa, u oʻzi yopiladi.',
      turnOn: 'Qulfni ochish',
      turnOff: 'Qulflash',
      lock: 'Parol bilan himoyalash',
      lockHint: 'Parol qoʻyilsa, bu brauzerdan foydalanadigan boshqa odam qulfni ocha olmaydi. Fayllaringizni oʻqiy oladigan odamni esa parol toʻxtatmaydi.',
      locked: 'Qulfni ochish uchun parol kerak.',
      unlocked: 'Bu brauzerdan foydalanadigan har kim qulfni ocha oladi.',
      actors: { creator: 'Siz' },
      actions: { mode_on: 'Ruxsatlar qulfi ochildi', mode_off: 'Ruxsatlar qulflandi' },
    },
    data: {
      dailyHint: (n: number) => `Oxirgi ${n} tasi saqlanadi. Ularda suhbatlar, fayllar, xotiralar va jurnal bor, API kalit esa hech qachon boʻlmaydi.`,
      restoreMode: 'Bu ruxsatlarni ham oʻzgartiradi, shuning uchun avval qulfni ochish kerak.',
      exportHint: 'Suhbatlar, fayllar, xotiralar va jurnal, boshqa dasturlar ham oʻqiy oladigan shaklda.',
    },
  },
  ru: {
    errors: {
      creator_only: 'Сначала разблокируйте разрешения в разделе «Безопасность».',
      file_too_large: 'Файл слишком большой. К сообщению можно приложить до 32 МБ.',
    },
    security: { more: 'Чтобы разрешить больше, сначала разблокируйте разрешения. Запретить можно всегда.' },
    recall: { switchHint: 'Если выключить, Argus здесь ничего не вспоминает о вас и не запоминает нового.' },
    creator: {
      on: 'Разрешения разблокированы',
      isOff: 'Разрешения заблокированы',
      offHint: 'Разблокируйте их, чтобы разрешить Argus больше. Они снова блокируются через 15 минут без изменений и при обновлении страницы.',
      turnOn: 'Разблокировать',
      turnOff: 'Заблокировать',
      lock: 'Защита паролем',
      lockHint: 'С паролем другие пользователи этого браузера не смогут разблокировать разрешения. Того, кто может читать ваши файлы, пароль не остановит.',
      locked: 'Чтобы разблокировать, нужен пароль.',
      unlocked: 'Разрешения может разблокировать любой, кто пользуется этим браузером.',
      actors: { creator: 'Вы' },
      actions: { mode_on: 'Разрешения разблокированы', mode_off: 'Разрешения заблокированы' },
    },
    data: {
      dailyHint: (n: number) => `Хранятся последние ${n}. В них беседы, файлы, память и журнал, но никогда нет ключа API.`,
      restoreMode: 'Это меняет и разрешения, поэтому сначала их нужно разблокировать.',
      exportHint: 'Беседы, файлы, память и журнал в форматах, которые читают и другие программы.',
    },
  },
}

/** The same words, with some put differently. */
export function reworded<T extends object>(words: T, others: Some<T>): T {
  const result = { ...words }
  for (const [key, other] of Object.entries(others) as [keyof T, T[keyof T]][]) {
    result[key] = typeof other === 'object' && other !== null ? (reworded(words[key] as object, other) as T[keyof T]) : other
  }
  return result
}

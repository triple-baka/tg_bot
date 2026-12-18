import traceback
from datetime import datetime

from config import CHANNEL_ID
from database import (
    add_message,
    add_user_tag,
    add_user_tag_by_id,
    deactivate_subscription,
    delete_messages,
    get_all_tags,
    get_all_tags_with_ids,
    get_delete_on_expiration,
    get_messages,
    get_user_tags,
    get_users_by_tag_id,
    normalize_tag,
    remove_user_tag_by_id,
    toggle_delete_on_expiration,
)
from telegram import InlineKeyboardButton, InlineKeyboardMarkup


#
# Подписи отправителей в истории диалога
#
SENDER_LABELS = {
    "user": "👤 Пользователь",
    "owner": "💼 Админ",
    "broadcast": "📢 Рассылка",
    "bot": "🤖 Бот",
}

#
# Все режимы ввода, которые сбрасываются при возврате в меню
#
INPUT_MODES = (
    "manual_add_user",
    "manual_remove_user",
    "broadcast_mode",
    "tag_broadcast_message",
    "create_tag_user",
    "broadcast_tag",
    "broadcast_tag_id",
    "chat_with",
)


def reset_input_modes(context):

    for key in INPUT_MODES:
        context.user_data.pop(key, None)


def build_main_keyboard():
    """Главное меню панели управления."""

    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📨 Активные разговоры", callback_data="owner_conversations")],
        [InlineKeyboardButton("📢 Сообщение всем пользователям", callback_data="owner_broadcast")],
        [InlineKeyboardButton("📢 Рассылка по тегу", callback_data="owner_tag_broadcast")],
        [InlineKeyboardButton("➕ Добавить пользователя в группу", callback_data="owner_add_user")],
        [InlineKeyboardButton("➖ Убрать пользователя из группы", callback_data="owner_remove_user")],
        [InlineKeyboardButton("📋 Все теги", callback_data="owner_all_tags")],
        [InlineKeyboardButton("👥 Пользователи по тегу", callback_data="owner_users_by_tag")],
    ])


def build_user_keyboard(user_id):
    """Меню конкретного пользователя."""

    delete_button_text = (
        "🗑 Удалять при окончании: ВКЛ"
        if get_delete_on_expiration(user_id)
        else "🗑 Удалять при окончании: ВЫКЛ"
    )

    return InlineKeyboardMarkup([
        [InlineKeyboardButton("💬 Открыть разговор", callback_data=f"conv_open_{user_id}")],
        [InlineKeyboardButton("📋 Теги", callback_data=f"tag_list_{user_id}")],
        [InlineKeyboardButton("🏷 Добавить тег", callback_data=f"tag_add_{user_id}")],
        [InlineKeyboardButton("❌ Удалить тег", callback_data=f"tag_remove_{user_id}")],
        [InlineKeyboardButton(delete_button_text, callback_data=f"toggle_delete_{user_id}")],
        [InlineKeyboardButton("➕ Добавить в группу", callback_data=f"add_{user_id}")],
        [InlineKeyboardButton("➖ Удалить из группы", callback_data=f"remove_{user_id}")],
        [InlineKeyboardButton("⬅️ Назад", callback_data="owner_back_conversations")],
    ])


def format_history(user_id, limit_chars=3700):
    """История диалога одним сообщением (лимит Telegram — 4096 символов)."""

    messages = get_messages(user_id)

    if not messages:
        return "Сообщений пока нет."

    blocks = []
    total = 0

    # идём от новых к старым, пока влезает
    for m in reversed(messages):

        try:
            ts = datetime.strptime(
                m["created_at"], "%Y-%m-%d %H:%M:%S"
            ).strftime("%d.%m %H:%M")
        except Exception:
            ts = m["created_at"]

        label = SENDER_LABELS.get(m["sender"], m["sender"])

        block = f"{ts} · {label}\n{m['text']}"
        block = block[:limit_chars]

        if total + len(block) + 2 > limit_chars:
            blocks.append("… более ранние сообщения скрыты")
            break

        blocks.append(block)
        total += len(block) + 2

    return "\n\n".join(reversed(blocks))


#
# Функция обработчик старта бота владельцем
#
async def owner_start(update, context):

#
# Сообщение панели управления
#
    await update.message.reply_text(
        "Панель управления",
        reply_markup=build_main_keyboard(),
    )


#
# Функция-обработчик нажатия на кнопки стартового меню
#
async def owner_button(
    update,
    context,
    get_all_users,
):

    query = update.callback_query

    data = query.data

    await query.answer()

    # Возврат в главное меню
    if data == "owner_back":

        reset_input_modes(context)

        await query.message.reply_text(
            "Панель управления",
            reply_markup=build_main_keyboard(),
        )

        return True

    # Возврат к списку разговоров
    if data == "owner_back_conversations":

        reset_input_modes(context)

        users = get_all_users()

        keyboard = []

        for user_id, username in users:
            keyboard.append([
                InlineKeyboardButton(
                    "Написать пользователю\n" + f"{username} ({user_id})",
                    callback_data=f"open_{user_id}",
                )
            ])

        keyboard.append([
            InlineKeyboardButton(
                "⬅️ Назад",
                callback_data="owner_back",
            )
        ])

        await query.message.reply_text(
            "Активные разговоры:",
            reply_markup=InlineKeyboardMarkup(keyboard),
        )

        return True

    # Возврат в меню конкретного пользователя
    if data.startswith("owner_back_user_"):

        reset_input_modes(context)

        user_id = int(data.replace("owner_back_user_", ""))

        await query.message.reply_text(
            f"Пользователь: {user_id}",
            reply_markup=build_user_keyboard(user_id),
        )

        return True

#
# Обработка нажатия на кнопку "Активные разговоры"
#
    if data == "owner_conversations":

        users = get_all_users()

        buttons = []

        for user_id, username in users:

#
# Кнопка выбора каждого пользователя
#
            buttons.append([
                InlineKeyboardButton(
                    f"{username} ({user_id})",
                    callback_data=f"open_{user_id}",
                )
            ])

#
# Кнопка если разговоров с пользователями нету
#
        if not buttons:

            buttons.append([
                InlineKeyboardButton(
                    "Нет пользователей",
                    callback_data="noop",
                )
            ])

        buttons.append([
            InlineKeyboardButton(
                "⬅️ Назад",
                callback_data="owner_back",
            )
        ])

#
# Сообщение меню разговоров с пользователями
#
        await query.message.reply_text(
            "Активные разговоры:",
            reply_markup=InlineKeyboardMarkup(buttons),
        )

        return True

    if data == "owner_add_user":

        keyboard = [[
            InlineKeyboardButton(
                "⬅️ Назад",
                callback_data="owner_back",
            )
        ]]

        context.user_data["manual_add_user"] = True

#
# Сообщение добавления пользователя вручную
#
        await query.message.reply_text(
            "Пришлите ID пользователя которого нужно добавить:",
            reply_markup=InlineKeyboardMarkup(keyboard),
        )

        return True

    if data == "owner_remove_user":

        keyboard = [[
            InlineKeyboardButton(
                "⬅️ Назад",
                callback_data="owner_back",
            )
        ]]

        context.user_data["manual_remove_user"] = True

#
# Сообщение удаления пользователя вручную
#
        await query.message.reply_text(
            "Пришлите ID пользователя которого нужно удалить:",
            reply_markup=InlineKeyboardMarkup(keyboard),
        )

        return True

    if data == "owner_broadcast":

        keyboard = [[
            InlineKeyboardButton(
                "⬅️ Назад",
                callback_data="owner_back",
            )
        ]]

        context.user_data["broadcast_mode"] = True

#
# Сообщение рассылки
#
        await query.message.reply_text(
            "Напишите сообщение всем пользователям:",
            reply_markup=InlineKeyboardMarkup(keyboard),
        )

        return True

    if data == "owner_tag_broadcast":

        tags = get_all_tags_with_ids()

        if not tags:
            await query.message.reply_text("❌ Тегов пока нет.")
            return True

        keyboard = []

        for tag_id, tag, count in tags:
            keyboard.append([
                InlineKeyboardButton(
                    f"🏷 {tag}",
                    callback_data=f"broadcast_tag_{tag_id}",
                )
            ])

        keyboard.append([
            InlineKeyboardButton(
                "⬅️ Назад",
                callback_data="owner_back",
            )
        ])

        await query.message.reply_text(
            "Выберите тег для рассылки:",
            reply_markup=InlineKeyboardMarkup(keyboard),
        )

        return True

#
# Открыть разговор: показать историю из базы
#
    if data.startswith("conv_open_"):

        user_id = int(data.replace("conv_open_", ""))

        # выходим из режима чата, если он был включён
        context.user_data.pop("chat_with", None)

        keyboard = [
            [InlineKeyboardButton("✍️ Написать сообщение", callback_data=f"conv_write_{user_id}")],
            [InlineKeyboardButton("🗑 Закрыть разговор", callback_data=f"conv_close_{user_id}")],
            [InlineKeyboardButton("⬅️ Назад", callback_data=f"open_{user_id}")],
        ]

        await query.message.reply_text(
            f"💬 Разговор с пользователем {user_id}\n\n"
            + format_history(user_id),
            reply_markup=InlineKeyboardMarkup(keyboard),
        )

        return True

#
# Войти в режим чата с пользователем
#
    if data.startswith("conv_write_"):

        user_id = int(data.replace("conv_write_", ""))

        context.user_data["chat_with"] = user_id

        keyboard = [[
            InlineKeyboardButton(
                "⬅️ К разговору",
                callback_data=f"conv_open_{user_id}",
            )
        ]]

        await query.message.reply_text(
            f"✍️ Режим чата с пользователем {user_id}.\n"
            "Всё, что вы напишете, уйдёт ему. Выйти: «К разговору».",
            reply_markup=InlineKeyboardMarkup(keyboard),
        )

        return True

#
# Закрыть разговор: удалить историю и вернуться в меню пользователя
#
    if data.startswith("conv_close_"):

        user_id = int(data.replace("conv_close_", ""))

        delete_messages(user_id)

        context.user_data.pop("chat_with", None)

        await query.message.reply_text("🗑 Разговор удалён.")

        await query.message.reply_text(
            f"Пользователь: {user_id}",
            reply_markup=build_user_keyboard(user_id),
        )

        return True

#
# Меню пользователя
#
    if data.startswith("open_"):

        user_id = int(data.replace("open_", ""))

        await query.message.reply_text(
            f"Пользователь: {user_id}",
            reply_markup=build_user_keyboard(user_id),
        )

        return True

#
# Переключение автоудаления
#
    if data.startswith("toggle_delete_"):

        user_id = int(data.replace("toggle_delete_", ""))

        new_value = toggle_delete_on_expiration(user_id)

        if new_value is None:
            await query.answer(
                "Пользователь не найден.",
                show_alert=True,
            )
            return True

        await query.edit_message_reply_markup(
            reply_markup=build_user_keyboard(user_id)
        )

        return True

    if data.startswith("tag_add_"):

        user_id = int(data.replace("tag_add_", ""))

        tags = get_all_tags_with_ids()

        keyboard = []

        for tag_id, tag, count in tags:
            keyboard.append([
                InlineKeyboardButton(
                    f"🏷 {tag}",
                    callback_data=f"add_existing_tag|{user_id}|{tag_id}",
                )
            ])

        keyboard.append([
            InlineKeyboardButton(
                "➕ Создать новый тег",
                callback_data=f"new_tag|{user_id}",
            )
        ])

        keyboard.append([
            InlineKeyboardButton(
                "⬅️ Назад",
                callback_data=f"owner_back_user_{user_id}",
            )
        ])

        await query.message.reply_text(
            "Выберите тег:",
            reply_markup=InlineKeyboardMarkup(keyboard),
        )

        return True

    if data.startswith("tag_list_"):

        user_id = int(data.replace("tag_list_", ""))

        tags = get_user_tags(user_id)

        keyboard = [[
            InlineKeyboardButton(
                "⬅️ Назад",
                callback_data=f"owner_back_user_{user_id}",
            )
        ]]

#
# Список тегов пользователя (или сообщение, что тегов нет)
#
        await query.message.reply_text(
            "Теги:\n" + "\n".join(tags) if tags else "Нет тегов",
            reply_markup=InlineKeyboardMarkup(keyboard),
        )

        return True

#
# Меню удаления тегов пользователя
#
    if data.startswith("tag_remove_"):

        user_id = int(data.replace("tag_remove_", ""))

        tags = get_user_tags(user_id)

        if not tags:
            await query.message.reply_text(
                "У пользователя нет тегов."
            )
            return True

        all_tags = get_all_tags_with_ids()

        tag_ids = {
            name: tag_id
            for tag_id, name, count in all_tags
        }

        keyboard = []

        for tag in tags:

            tag_id = tag_ids.get(tag)

            if tag_id is None:
                continue

            keyboard.append([
                InlineKeyboardButton(
                    f"❌ {tag}",
                    callback_data=f"delete_tag|{user_id}|{tag_id}",
                )
            ])

        keyboard.append([
            InlineKeyboardButton(
                "⬅️ Назад",
                callback_data=f"owner_back_user_{user_id}",
            )
        ])

        await query.message.reply_text(
            "Выберите тег для удаления:",
            reply_markup=InlineKeyboardMarkup(keyboard),
        )

        return True

    if data.startswith("add_existing_tag|"):

        _, user_id, tag_id = data.split("|")

        user_id = int(user_id)
        tag_id = int(tag_id)

        add_user_tag_by_id(user_id, tag_id)

        tag = next(
            (
                name
                for tid, name, count in get_all_tags_with_ids()
                if tid == tag_id
            ),
            None,
        )

        await query.message.reply_text(
            f"✅ Тег {tag} добавлен пользователю {user_id}."
        )

        return True

    if data.startswith("new_tag|"):

        user_id = int(data.split("|", 1)[1])

        context.user_data["create_tag_user"] = user_id

        keyboard = [[
            InlineKeyboardButton(
                "⬅️ Назад",
                callback_data=f"owner_back_user_{user_id}",
            )
        ]]

#
# Сообщение создания нового тега
#
        await query.message.reply_text(
            "Введите название нового тега:",
            reply_markup=InlineKeyboardMarkup(keyboard),
        )

        return True

    if data.startswith("broadcast_tag_"):

        tag_id = int(data.replace("broadcast_tag_", ""))

        tag = next(
            (
                name
                for tid, name, count in get_all_tags_with_ids()
                if tid == tag_id
            ),
            None,
        )

        if tag is None:
            await query.message.reply_text("❌ Тег не найден.")
            return True

        context.user_data["broadcast_tag_id"] = tag_id
        context.user_data["broadcast_tag"] = tag
        context.user_data["tag_broadcast_message"] = True

        keyboard = [[
            InlineKeyboardButton(
                "⬅️ Назад",
                callback_data="owner_back",
            )
        ]]

        await query.message.reply_text(
            f"Введите сообщение для пользователей с тегом {tag}:",
            reply_markup=InlineKeyboardMarkup(keyboard),
        )

        return True

    if data.startswith("delete_tag|"):

        _, user_id, tag_id = data.split("|")

        user_id = int(user_id)
        tag_id = int(tag_id)

        remove_user_tag_by_id(user_id, tag_id)

        await query.message.reply_text(
            "✅ Тег удалён."
        )

        return True

    if data.startswith("add_"):

        keyboard = [[
            InlineKeyboardButton(
                "⬅️ Назад",
                callback_data="owner_back",
            )
        ]]

        user_id = int(data.replace("add_", ""))

        try:

            invite = await context.bot.create_chat_invite_link(
                chat_id=CHANNEL_ID,
                member_limit=1,
            )

            link_text = "Ссылка для входа:\n\n" f"{invite.invite_link}"

#
# Сообщение пользователю при добавлении его вручную
#
            await context.bot.send_message(
                user_id,
                link_text,
            )

            add_message(user_id, "owner", link_text)

#
# Сообщение админу при добавлении пользователя вручную
#
            await query.message.reply_text(
                "✅ Ссылка отправлена.",
                reply_markup=InlineKeyboardMarkup(keyboard),
            )

        except Exception as e:

            traceback.print_exc()

#
# Сообщение админу на случай ошибки при добавлении пользователя вручную
#
            await query.message.reply_text(
                f"Ошибка:\n{e}",
                reply_markup=InlineKeyboardMarkup(keyboard),
            )

        return True

    if data.startswith("remove_"):

        keyboard = [[
            InlineKeyboardButton(
                "⬅️ Назад",
                callback_data="owner_back",
            )
        ]]

        user_id = int(data.replace("remove_", ""))

        try:

            await context.bot.ban_chat_member(
                CHANNEL_ID,
                user_id,
            )

            await context.bot.unban_chat_member(
                CHANNEL_ID,
                user_id,
            )

            deactivate_subscription(user_id)

#
# Сообщение админу при удалении пользователя вручную
#
            await query.message.reply_text(
                "✅ Пользователь удалён из канала.",
                reply_markup=InlineKeyboardMarkup(keyboard),
            )

        except Exception as e:

#
# Сообщение админу на случай ошибки при удалении пользователя вручную
#
            await query.message.reply_text(
                f"Ошибка:\n{e}",
                reply_markup=InlineKeyboardMarkup(keyboard),
            )

        return True

    if data == "owner_all_tags":

        keyboard = [[
            InlineKeyboardButton(
                "⬅️ Назад",
                callback_data="owner_back",
            )
        ]]

        tags = get_all_tags()

        if not tags:
            await query.message.reply_text(
                "❌ Тегов пока нет."
            )
            return True

        message = "📋 Все существующие теги:\n\n"

        for tag, count in tags:

            message += (
                f"🏷 {tag} — {count} пользователей\n"
            )

        await query.message.reply_text(
            message,
            reply_markup=InlineKeyboardMarkup(keyboard),
        )

        return True

    if data == "owner_users_by_tag":

        tags = get_all_tags_with_ids()

        if not tags:
            await query.message.reply_text("❌ Тегов пока нет.")
            return True

        keyboard = []

        for tag_id, tag, count in tags:
            keyboard.append([
                InlineKeyboardButton(
                    f"🏷 {tag} ({count})",
                    callback_data=f"view_tag_users|{tag_id}",
                )
            ])

        keyboard.append([
            InlineKeyboardButton(
                "⬅️ Назад",
                callback_data="owner_back",
            )
        ])

        await query.message.reply_text(
            "Выберите тег, чтобы посмотреть пользователей:",
            reply_markup=InlineKeyboardMarkup(keyboard),
        )

        return True

    if data.startswith("view_tag_users|"):

        tag_id = int(data.split("|", 1)[1])

        tag = next(
            (
                name
                for tid, name, count in get_all_tags_with_ids()
                if tid == tag_id
            ),
            None,
        )

        if tag is None:
            await query.message.reply_text("❌ Тег не найден.")
            return True

        users = get_users_by_tag_id(tag_id)

        keyboard = [[
            InlineKeyboardButton(
                "⬅️ Назад",
                callback_data="owner_back",
            )
        ]]

        if not users:
            await query.message.reply_text(
                f"❌ Пользователей с тегом {tag} нет.",
                reply_markup=InlineKeyboardMarkup(keyboard),
            )
            return True

        message = f"👥 Пользователи с тегом {tag}:\n\n"

        for user_id, username in users:

            username_text = f"@{username}" if username else "Без username"

            message += (
                f"👤 {username_text}\n"
                f"🆔 {user_id}\n\n"
            )

        await query.message.reply_text(
            message,
            reply_markup=InlineKeyboardMarkup(keyboard),
        )

        return True

    if data == "noop":
        return True

    return False


async def owner_message(
    update,
    context,
    get_all_users,
):

    text = update.message.text

    if context.user_data.get("create_tag_user") is not None:

        user_id = context.user_data.pop("create_tag_user")

        tag = normalize_tag(text)

        add_user_tag(
            user_id,
            tag,
        )

#
# Сообщение-подтверждение добавления созданного тега пользователю
#
        await update.message.reply_text(f"✅ Новый тег {tag} создан и добавлен.")

        return

    if context.user_data.get("manual_add_user"):

        context.user_data["manual_add_user"] = False

        try:

            user_id = int(text)

            invite = await context.bot.create_chat_invite_link(
                chat_id=CHANNEL_ID,
                member_limit=1,
            )

            link_text = "Ссылка:\n\n" f"{invite.invite_link}"

#
# Сообщение пользователю со ссылкой на канал при добавлении его вручную (по айди)
#
            await context.bot.send_message(
                user_id,
                link_text,
            )

            add_message(user_id, "owner", link_text)

#
# Сообщение подтверждение отправки пользователю ссылки (по айди)
#
            await update.message.reply_text("✅ Ссылка отправлена.")

        except Exception as e:

            await update.message.reply_text(str(e))

        return

    if context.user_data.get("manual_remove_user"):

        context.user_data["manual_remove_user"] = False

        try:

            user_id = int(text)

            await context.bot.ban_chat_member(
                CHANNEL_ID,
                user_id,
            )

            await context.bot.unban_chat_member(
                CHANNEL_ID,
                user_id,
            )

            deactivate_subscription(user_id)

#
# Сообщение-подтверждение удаления пользователя из канала вручную (по айди)
#
            await update.message.reply_text("✅ Пользователь удалён.")

        except Exception as e:

            await update.message.reply_text(str(e))

        return

    if context.user_data.get("tag_broadcast_message"):

        context.user_data["tag_broadcast_message"] = False

        tag_id = context.user_data.pop("broadcast_tag_id")
        tag = context.user_data.pop("broadcast_tag")

        users = get_users_by_tag_id(tag_id)

        count = 0

        for user_id, username in users:

            try:

                await context.bot.send_message(
                    user_id,
                    f"📢 Сообщение владельца:\n\n{text}",
                    reply_markup=InlineKeyboardMarkup([[
                        InlineKeyboardButton(
                            "↩️ Ответить",
                            callback_data="contact_owner",
                        )
                    ]]),
                )

                add_message(user_id, "broadcast", text)

                count += 1

            except Exception:
                pass

        await update.message.reply_text(
            f"✅ Рассылка по тегу {tag} завершена.\n"
            f"Отправлено: {count} пользователям"
        )

        return

    if context.user_data.get("broadcast_mode"):

        context.user_data["broadcast_mode"] = False

        users = get_all_users()

        count = 0

        for (user_id, _) in users:

            try:

#
# Сообщение пользователю от владельца (при рассылке всем)
#
                await context.bot.send_message(
                    user_id,
                    f"📢 Сообщение владельца:\n\n{text}",
                    reply_markup=InlineKeyboardMarkup([
                        [
                            InlineKeyboardButton(
                                "↩️ Ответить",
                                callback_data="contact_owner",
                            )
                        ]
                    ]),
                )

                add_message(user_id, "broadcast", text)

                count += 1

            except Exception:

                pass

#
# Сообщение-подтверждение успешной рассылки всем
#
        await update.message.reply_text(f"Отправлено: {count} пользователям")

        return

#
# Режим чата с выбранным пользователем
#
    selected_user = context.user_data.get("chat_with")

    if not selected_user:

#
# Сообщение админу если он пишет боту, не включив режим чата
#
        await update.message.reply_text(
            "Сначала выберите пользователя и нажмите «Написать сообщение»."
        )

        return

    try:

#
# Сообщение пользователю от владельца (если админ пишет лично ему)
#
        await context.bot.send_message(
            selected_user,
            f"📢 Сообщение владельца:\n\n{text}",
            reply_markup=InlineKeyboardMarkup([
                [
                    InlineKeyboardButton(
                        "↩️ Ответить",
                        callback_data="contact_owner",
                    )
                ]
            ]),
        )

        add_message(selected_user, "owner", text)

#
# Сообщение-подтверждение отправки пользователю от владельца
#
        await update.message.reply_text(
            "Сообщение отправлено.",
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton(
                    "⬅️ К разговору",
                    callback_data=f"conv_open_{selected_user}",
                )
            ]]),
        )

    except Exception as e:

        await update.message.reply_text(str(e))
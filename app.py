import os
import random
import threading
import time
import discord

from discord import app_commands
from discord.ext import commands
from flask import Flask, render_template, render_template_string, request, redirect, url_for, jsonify
from supabase import create_client, Client

OWNER_ID = 1327939431608483895

DISCORD_TOKEN = os.environ.get("DISCORD_TOKEN", "").strip()
DISCORD_CLIENT_ID = os.environ.get("DISCORD_CLIENT_ID", "").strip()
DISCORD_CLIENT_SECRET = os.environ.get("DISCORD_CLIENT_SECRET", "").strip()
SUPABASE_URL = os.environ.get("SUPABASE_URL", "").strip().strip('"').strip("'")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY", "").strip().strip('"').strip("'")
RENDER_EXTERNAL_URL = os.environ.get("RENDER_EXTERNAL_URL", "").strip().rstrip("/")

if not SUPABASE_URL or not SUPABASE_KEY:
    raise RuntimeError("Missing SUPABASE_URL or SUPABASE_KEY in Render Environment Variables.")

supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

JOBS_LIST = {
    "beggar": {
        "salary_min": 10,
        "salary_max": 40,
        "cooldown": 30,
        "description": "Beg strangers for spare change on the street corner."
    },
    "gamer": {
        "salary_min": 50,
        "salary_max": 150,
        "cooldown": 60,
        "description": "Stream voxel sandbox games and build a digital fanbase."
    },
    "developer": {
        "salary_min": 150,
        "salary_max": 450,
        "cooldown": 120,
        "description": "Write cloud systems, microcontrollers, and custom Discord bots."
    }
}

CAR_CATALOG = {
    "starter kart": {
        "name": "Starter Kart",
        "rarity": "COMMON",
        "color": "#95a5a6",
        "top_speed": 145,
        "accel": 8.9,
        "handling": 65,
        "braking": 60,
        "hp": 110,
        "drivetrain": "RWD",
        "weight": 680,
        "flag": "🇯🇵",
        "emoji": "🛺"
    },
    "honda civic type r": {
        "name": "Honda Civic Type R",
        "rarity": "UNCOMMON",
        "color": "#2ecc71",
        "top_speed": 225,
        "accel": 5.4,
        "handling": 78,
        "braking": 76,
        "hp": 315,
        "drivetrain": "FWD",
        "weight": 1430,
        "flag": "🇯🇵",
        "emoji": "🚗"
    },
    "bmw m4": {
        "name": "BMW M4",
        "rarity": "RARE",
        "color": "#3498db",
        "top_speed": 252,
        "accel": 4.1,
        "handling": 84,
        "braking": 82,
        "hp": 625,
        "drivetrain": "RWD",
        "weight": 1575,
        "flag": "🇩🇪",
        "emoji": "🚙"
    },
    "nissan gt-r": {
        "name": "Nissan GT-R",
        "rarity": "EPIC",
        "color": "#9b59b6",
        "top_speed": 315,
        "accel": 2.9,
        "handling": 90,
        "braking": 88,
        "hp": 710,
        "drivetrain": "AWD",
        "weight": 1752,
        "flag": "🇯🇵",
        "emoji": "🏎️"
    },
    "bugatti chiron": {
        "name": "Bugatti Chiron",
        "rarity": "LEGENDARY",
        "color": "#f1c40f",
        "top_speed": 420,
        "accel": 2.4,
        "handling": 95,
        "braking": 96,
        "hp": 1500,
        "drivetrain": "AWD",
        "weight": 1995,
        "flag": "🇫🇷",
        "emoji": "🚀"
    }
}

FISH_CATALOG = [
    {"name": "Old Boot", "emoji": "🥾", "value": 5, "weight": 20},
    {"name": "Sardine", "emoji": "🐟", "value": 25, "weight": 35},
    {"name": "Clownfish", "emoji": "🐠", "value": 60, "weight": 25},
    {"name": "Pufferfish", "emoji": "🐡", "value": 120, "weight": 12},
    {"name": "Shark", "emoji": "🦈", "value": 350, "weight": 6},
    {"name": "Golden Whale", "emoji": "🐋", "value": 1000, "weight": 2},
]

app = Flask(__name__)

@app.after_request
def allow_discord_iframe(response):
    response.headers["Content-Security-Policy"] = (
        "frame-ancestors 'self' https://discord.com https://*.discord.com https://*.discordsays.com;"
    )
    response.headers.pop("X-Frame-Options", None)
    return response


FISH_COOLDOWNS = {}


def is_owner(user_id) -> bool:
    try:
        return int(user_id) == OWNER_ID
    except (TypeError, ValueError):
        return False


def can_manage_money(interaction: discord.Interaction) -> bool:
    if is_owner(interaction.user.id):
        return True
    if interaction.guild and isinstance(interaction.user, discord.Member):
        return interaction.user.guild_permissions.administrator
    return False


def get_car_specs(item_name: str):
    key = item_name.strip().lower()
    if key in CAR_CATALOG:
        return CAR_CATALOG[key]
    for k, value in CAR_CATALOG.items():
        if k in key or key in k:
            return value
    return None


def get_user_cars(user_id):
    if is_owner(user_id):
        return list(CAR_CATALOG.values())

    profile = get_profile(user_id)
    inv = profile.get("inventory") or []
    owned = []
    seen = set()

    for item in inv:
        specs = get_car_specs(item)
        if specs and specs["name"] not in seen:
            owned.append(specs)
            seen.add(specs["name"])

    if not owned:
        owned.append(CAR_CATALOG["starter kart"])

    return owned


def get_profile(user_id):
    uid = str(user_id)
    res = supabase.table("users").select("*").eq("user_id", uid).execute()

    if not res.data:
        new_profile = {
            "user_id": uid,
            "wallet": 0,
            "bank": 0,
            "inventory": [],
            "job": "beggar",
            "last_work": 0
        }
        supabase.table("users").insert(new_profile).execute()
        return new_profile

    profile = res.data[0]
    if profile.get("job") not in JOBS_LIST:
        profile["job"] = "beggar"
    if profile.get("inventory") is None:
        profile["inventory"] = []
    return profile


def update_balance(user_id, wallet_change=0, bank_change=0):
    if is_owner(user_id):
        return

    profile = get_profile(user_id)
    new_wallet = max(0, int(profile.get("wallet", 0)) + wallet_change)
    new_bank = max(0, int(profile.get("bank", 0)) + bank_change)

    supabase.table("users").update({
        "wallet": new_wallet,
        "bank": new_bank
    }).eq("user_id", str(user_id)).execute()


def add_to_inventory(user_id, item_name):
    profile = get_profile(user_id)
    inventory = list(profile.get("inventory") or [])
    inventory.append(item_name)

    supabase.table("users").update({
        "inventory": inventory
    }).eq("user_id", str(user_id)).execute()


def remove_items_from_inventory(user_id, items_to_remove: list):
    profile = get_profile(user_id)
    inventory = list(profile.get("inventory") or [])
    for item in items_to_remove:
        if item in inventory:
            inventory.remove(item)

    supabase.table("users").update({
        "inventory": inventory
    }).eq("user_id", str(user_id)).execute()


def set_user_job(user_id, job_name):
    get_profile(user_id)
    supabase.table("users").update({
        "job": job_name
    }).eq("user_id", str(user_id)).execute()


def update_work_timestamp(user_id):
    get_profile(user_id)
    supabase.table("users").update({
        "last_work": int(time.time())
    }).eq("user_id", str(user_id)).execute()


def get_shop_items():
    res = supabase.table("shop").select("*").execute()
    return res.data or []


def build_car_card_embed(car: dict):
    def bar(value, max_value):
        filled = max(1, min(10, round((value / max_value) * 10)))
        return "🟪" * filled + "⬛" * (10 - filled)

    accel_score = max(10, min(100, int((10.5 - car["accel"]) * 12)))
    embed = discord.Embed(
        title=f"{car['flag']} {car['name'].upper()}  •  [{car['rarity']}]",
        color=int(car["color"].replace("#", ""), 16)
    )
    embed.description = (
        f"⏱️ **TOP SPEED:** `{car['top_speed']} KM/H`\n{bar(car['top_speed'], 430)}\n"
        f"🚀 **ACCELERATION:** `{car['accel']}s (0-100)`\n{bar(accel_score, 100)}\n"
        f"🛞 **HANDLING:** `{car['handling']}/100`\n{bar(car['handling'], 100)}\n"
        f"🛑 **BRAKING:** `{car['braking']}/100`\n{bar(car['braking'], 100)}\n\n"
        f"🐎 **HORSEPOWER:** `{car['hp']} HP`  |  ⚙️ **DRIVETRAIN:** `{car['drivetrain']}`  |  ⚖️ **WEIGHT:** `{car['weight']} KG`"
    )
    return embed


# ==================== WEBSITE & SHOP MANAGER ====================

DASHBOARD_HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Bot Shop Manager</title>
    <style>
        body { font-family: system-ui, sans-serif; background: #1e1f22; color: #f2f3f5; max-width: 720px; margin: 40px auto; padding: 0 20px; }
        h1, h2 { color: #fff; }
        .card { background: #2b2d31; padding: 20px; border-radius: 10px; margin-bottom: 24px; }
        form.add-form { display: flex; gap: 10px; flex-wrap: wrap; }
        input { flex: 1; min-width: 160px; padding: 10px 12px; border-radius: 6px; border: 1px solid #3f4147; background: #1e1f22; color: #fff; font-size: 15px; }
        button { padding: 10px 18px; border: 0; border-radius: 6px; font-weight: 600; cursor: pointer; }
        .btn-add { background: #5865f2; color: white; }
        .btn-remove { background: #da373c; color: white; }
        .item-row { display: flex; justify-content: space-between; align-items: center; padding: 12px 0; border-bottom: 1px solid #3f4147; }
        .item-price { color: #2ecc71; font-weight: bold; margin-left: 8px; }
    </style>
</head>
<body>
    <h1>🛒 Discord Shop Manager</h1>
    <div class="card">
        <h2>Add New Shop Item</h2>
        <form class="add-form" method="POST" action="/">
            <input type="hidden" name="action" value="add">
            <input type="text" name="name" placeholder="Item Name (e.g. BMW M4)" required>
            <input type="number" name="price" placeholder="Price" min="1" required>
            <button class="btn-add" type="submit">Add Item</button>
        </form>
    </div>
    <div class="card">
        <h2>Current Shop Items ({{ items|length }})</h2>
        {% if items %}
            {% for item in items %}
            <div class="item-row">
                <div><strong>{{ item.name }}</strong><span class="item-price">${{ "{:,}".format(item.price|int) }}</span></div>
                <form method="POST" action="/">
                    <input type="hidden" name="action" value="remove">
                    <input type="hidden" name="item_name" value="{{ item.name }}">
                    <button class="btn-remove" type="submit">Remove</button>
                </form>
            </div>
            {% endfor %}
        {% else %}
            <p>No items currently in the shop.</p>
        {% endif %}
    </div>
</body>
</html>
"""

@app.route("/", methods=["GET", "POST"])
def index():
    if request.method == "GET" and request.args.get("frame_id"):
        return render_template("activity.html", client_id=DISCORD_CLIENT_ID)

    if request.method == "POST":
        action = request.form.get("action")
        if action == "add":
            name = request.form.get("name", "").strip()
            price = request.form.get("price", "0").strip()
            if name and price.isdigit() and int(price) > 0:
                supabase.table("shop").insert({
                    "name": name,
                    "price": int(price)
                }).execute()
        elif action == "remove":
            item_name = request.form.get("item_name", "").strip()
            if item_name:
                supabase.table("shop").delete().eq("name", item_name).execute()
        return redirect(url_for("index"))

    items = get_shop_items()
    return render_template_string(DASHBOARD_HTML, items=items)


@app.route("/health")
def health():
    return jsonify({"status": "ok"}), 200


# ==================== DISCORD BOT SETUP ====================

intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents)


@bot.event
async def on_ready():
    print(f"Logged in as {bot.user} (ID: {bot.user.id})")
    try:
        # Global sync makes commands available across servers (may take time to update).
        synced = await bot.tree.sync()
        print(f"Synced {len(synced)} global slash commands.")

        # Copy and sync commands to each connected server for faster updates.
        for guild in bot.guilds:
            bot.tree.copy_global_to(guild=guild)
            await bot.tree.sync(guild=guild)
        print(f"Synced commands instantly to {len(bot.guilds)} server(s).")
    except Exception as e:
        print(f"Failed to sync commands: {e}")


@bot.command(name="sync")
async def sync_commands(ctx: commands.Context):
    if not is_owner(ctx.author.id):
        return
    if ctx.guild is None:
        await ctx.send("Use this command inside a server.")
        return
    bot.tree.copy_global_to(guild=ctx.guild)
    synced = await bot.tree.sync(guild=ctx.guild)
    await ctx.send(f"⚡ Instantly synced **{len(synced)}** slash commands to this server!")


# ==================== FISHING COMMANDS ====================

@bot.tree.command(name="fish", description="Cast your line and catch a fish (1 min cooldown)")
async def fish(interaction: discord.Interaction):
    user_id = interaction.user.id
    now = time.time()
    cooldown = 60
    last_used = FISH_COOLDOWNS.get(user_id, 0)

    if not is_owner(user_id) and now - last_used < cooldown:
        remaining = int(cooldown - (now - last_used))
        await interaction.response.send_message(
            f"⏳ Your line is still tangled! Wait **{remaining}s** before fishing again.",
            ephemeral=True
        )
        return

    FISH_COOLDOWNS[user_id] = now
    weights = [f["weight"] for f in FISH_CATALOG]
    caught = random.choices(FISH_CATALOG, weights=weights, k=1)[0]
    add_to_inventory(user_id, caught["name"])

    embed = discord.Embed(
        title="🎣 Fishing Trip",
        description=(
            f"You cast your line into the water and caught a {caught['emoji']} **{caught['name']}**!\n"
            f"💰 Estimated Value: **`${caught['value']}`**\n\n"
            "*Use `/sellfish` to sell your catch for cash!*"
        ),
        color=0x1ABC9C
    )
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="sellfish", description="Sell all the fish in your inventory for cash")
async def sellfish(interaction: discord.Interaction):
    user_id = interaction.user.id
    profile = get_profile(user_id)
    inventory = profile.get("inventory") or []
    price_map = {f["name"]: f["value"] for f in FISH_CATALOG}
    emoji_map = {f["name"]: f["emoji"] for f in FISH_CATALOG}
    fish_to_sell = [item for item in inventory if item in price_map]

    if not fish_to_sell:
        await interaction.response.send_message(
            "🪣 You don't have any fish in your inventory to sell! Use `/fish` first.",
            ephemeral=True
        )
        return

    total_earned = sum(price_map[name] for name in fish_to_sell)
    remove_items_from_inventory(user_id, fish_to_sell)
    update_balance(user_id, wallet_change=total_earned)

    summary_lines = []
    for fish_name in sorted(set(fish_to_sell)):
        count = fish_to_sell.count(fish_name)
        subtotal = count * price_map[fish_name]
        summary_lines.append(
            f"{emoji_map[fish_name]} **{count}x {fish_name}** — `${subtotal}`"
        )

    embed = discord.Embed(
        title="💰 Fish Market",
        description="\n".join(summary_lines) +
                    f"\n\n**Total Earned:** `${total_earned}` added to your wallet!",
        color=0x2ECC71
    )
    await interaction.response.send_message(embed=embed)


# ==================== ECONOMY & LEADERBOARD COMMANDS ====================

@bot.tree.command(name="balance", description="Check your wallet and bank balance")
async def balance(interaction: discord.Interaction, member: discord.Member = None):
    target = member or interaction.user
    if is_owner(target.id):
        embed = discord.Embed(
            title=f"💳 {target.display_name}'s Balance",
            description="💵 **Wallet:** `∞`\n🏦 **Bank:** `∞`",
            color=0xF1C40F
        )
        await interaction.response.send_message(embed=embed)
        return

    profile = get_profile(target.id)
    embed = discord.Embed(
        title=f"💳 {target.display_name}'s Balance",
        description=(
            f"💵 **Wallet:** `${profile.get('wallet', 0):,}`\n"
            f"🏦 **Bank:** `${profile.get('bank', 0):,}`"
        ),
        color=0x3498DB
    )
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="lb", description="Show the richest members leaderboard")
async def lb(interaction: discord.Interaction):
    await interaction.response.defer()
    res = supabase.table("users").select("user_id, wallet, bank").execute()
    users = res.data or []
    leaderboard_data = []

    for user_row in users:
        uid = user_row.get("user_id")
        if not uid or is_owner(uid):
            continue
        total = int(user_row.get("wallet") or 0) + int(user_row.get("bank") or 0)
        leaderboard_data.append((int(uid), total))

    leaderboard_data.sort(key=lambda row: row[1], reverse=True)
    top_users = leaderboard_data[:10]
    if not top_users:
        await interaction.followup.send("📉 No users found on the leaderboard yet.")
        return

    medals = {1: "🥇", 2: "🥈", 3: "🥉"}
    lines = []
    for pos, (uid, total) in enumerate(top_users, start=1):
        name = None
        if interaction.guild:
            member_obj = interaction.guild.get_member(uid)
            if member_obj:
                name = member_obj.display_name
        if not name:
            user_obj = bot.get_user(uid)
            if not user_obj:
                try:
                    user_obj = await bot.fetch_user(uid)
                except Exception:
                    user_obj = None
            name = user_obj.display_name if user_obj else f"User ({uid})"

        rank_badge = medals.get(pos, f"**#{pos}**")
        lines.append(f"{rank_badge} **{name}** — **`${total:,}`**")

    embed = discord.Embed(
        title="🏆 Richest Members Leaderboard",
        description="\n".join(lines),
        color=0xF1C40F
    )
    await interaction.followup.send(embed=embed)


@bot.tree.command(name="work", description="Work your current job to earn money")
async def work(interaction: discord.Interaction):
    user_id = interaction.user.id
    profile = get_profile(user_id)
    job_name = profile.get("job", "beggar")
    job_info = JOBS_LIST[job_name]
    now = int(time.time())
    last_work = int(profile.get("last_work", 0))
    cooldown = job_info["cooldown"]

    if not is_owner(user_id) and now - last_work < cooldown:
        remaining = cooldown - (now - last_work)
        await interaction.response.send_message(
            f"⏳ You are tired! Wait **{remaining}s** before working as a **{job_name}** again.",
            ephemeral=True
        )
        return

    earnings = random.randint(job_info["salary_min"], job_info["salary_max"])
    update_balance(user_id, wallet_change=earnings)
    update_work_timestamp(user_id)
    embed = discord.Embed(
        title=f"💼 Shift Complete ({job_name.title()})",
        description=f"{job_info['description']}\n\nYou earned **`${earnings}`**!",
        color=0x2ECC71
    )
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="job", description="Choose a job")
@app_commands.choices(role=[
    app_commands.Choice(name="Beggar ($10-$40 | 30s)", value="beggar"),
    app_commands.Choice(name="Gamer ($50-$150 | 60s)", value="gamer"),
    app_commands.Choice(name="Developer ($150-$450 | 120s)", value="developer"),
])
async def job(interaction: discord.Interaction, role: app_commands.Choice[str]):
    set_user_job(interaction.user.id, role.value)
    await interaction.response.send_message(
        f"✅ You are now employed as a **{role.value.title()}**!",
        ephemeral=True
    )


@bot.tree.command(name="deposit", description="Deposit money from your wallet into your bank")
async def deposit(interaction: discord.Interaction, amount: int):
    if amount <= 0:
        await interaction.response.send_message("❌ Enter an amount greater than 0.", ephemeral=True)
        return

    profile = get_profile(interaction.user.id)
    if profile.get("wallet", 0) < amount:
        await interaction.response.send_message(
            "❌ You don't have enough cash in your wallet.", ephemeral=True
        )
        return

    update_balance(interaction.user.id, wallet_change=-amount, bank_change=amount)
    await interaction.response.send_message(f"🏦 Deposited **`${amount:,}`** into your bank!")


@bot.tree.command(name="withdraw", description="Withdraw money from your bank to your wallet")
async def withdraw(interaction: discord.Interaction, amount: int):
    if amount <= 0:
        await interaction.response.send_message("❌ Enter an amount greater than 0.", ephemeral=True)
        return

    profile = get_profile(interaction.user.id)
    if profile.get("bank", 0) < amount:
        await interaction.response.send_message(
            "❌ You don't have enough money in your bank.", ephemeral=True
        )
        return

    update_balance(interaction.user.id, wallet_change=amount, bank_change=-amount)
    await interaction.response.send_message(f"💵 Withdrew **`${amount:,}`** into your wallet!")


@bot.tree.command(name="inventory", description="View your items and caught fish")
async def inventory(interaction: discord.Interaction):
    profile = get_profile(interaction.user.id)
    inv = profile.get("inventory") or []
    if not inv:
        await interaction.response.send_message("🎒 Your inventory is empty.", ephemeral=True)
        return

    emoji_map = {fish["name"]: fish["emoji"] for fish in FISH_CATALOG}
    lines = []
    for item in sorted(set(inv)):
        count = inv.count(item)
        prefix_emoji = emoji_map.get(item, "📦")
        lines.append(f"{prefix_emoji} **{item}** x{count}")

    embed = discord.Embed(
        title=f"🎒 {interaction.user.display_name}'s Inventory",
        description="\n".join(lines),
        color=0x9B59B6
    )
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="shop", description="View items and cars available to buy")
async def shop(interaction: discord.Interaction):
    items = get_shop_items()
    if not items:
        await interaction.response.send_message("🏪 The shop is currently empty.", ephemeral=True)
        return

    lines = [f"**{item['name']}** — `${int(item['price']):,}`" for item in items]
    embed = discord.Embed(
        title="🏪 Item & Car Shop",
        description="\n".join(lines),
        color=0xE67E22
    )
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="buy", description="Buy an item from the shop")
async def buy(interaction: discord.Interaction, item_name: str):
    items = get_shop_items()
    match = next(
        (item for item in items if item["name"].lower() == item_name.strip().lower()),
        None
    )
    if not match:
        await interaction.response.send_message("❌ Item not found in the shop.", ephemeral=True)
        return

    user_id = interaction.user.id
    price = int(match["price"])
    if not is_owner(user_id):
        profile = get_profile(user_id)
        if profile.get("wallet", 0) < price:
            await interaction.response.send_message(
                f"❌ You need **`${price:,}`** in your wallet to buy **{match['name']}**.",
                ephemeral=True
            )
            return
        update_balance(user_id, wallet_change=-price)

    add_to_inventory(user_id, match["name"])
    await interaction.response.send_message(
        f"🎉 You bought **{match['name']}** for **`${price:,}`**!"
    )


@bot.tree.command(name="garage", description="Inspect your owned cars")
async def garage(interaction: discord.Interaction):
    cars = get_user_cars(interaction.user.id)
    embed = build_car_card_embed(cars[0])
    embed.set_footer(
        text=f"You own {len(cars)} vehicle(s): " + ", ".join(car["name"] for car in cars)
    )
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="givemoney", description="Admin: Give money to a user")
async def givemoney(interaction: discord.Interaction, member: discord.Member, amount: int):
    if not can_manage_money(interaction):
        await interaction.response.send_message(
            "❌ You do not have permission to use this command.", ephemeral=True
        )
        return
    if amount <= 0:
        await interaction.response.send_message("❌ Amount must be greater than 0.", ephemeral=True)
        return

    update_balance(member.id, wallet_change=amount)
    await interaction.response.send_message(
        f"✅ Added **`${amount:,}`** to {member.mention}'s wallet."
    )


# ==================== RUN SERVER & BOT ====================

def run_flask():
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port, use_reloader=False)


if __name__ == "__main__":
    flask_thread = threading.Thread(target=run_flask, daemon=True)
    flask_thread.start()

    if not DISCORD_TOKEN:
        raise RuntimeError("Missing DISCORD_TOKEN in Render Environment Variables.")

    bot.run(DISCORD_TOKEN)

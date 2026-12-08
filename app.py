import os
import json
import time
import random
import secrets
import threading

import discord
from discord import app_commands
from discord.ext import commands
from flask import Flask, request, redirect, url_for, Response, jsonify
from supabase import create_client, Client


# ============================================================
# CONFIGURATION
# ============================================================

OWNER_ID = 1327939431608483895

DISCORD_TOKEN = os.environ.get("DISCORD_TOKEN", "").strip()
DISCORD_CLIENT_ID = os.environ.get("DISCORD_CLIENT_ID", "").strip()
DISCORD_CLIENT_SECRET = os.environ.get("DISCORD_CLIENT_SECRET", "").strip()

SUPABASE_URL = os.environ.get("SUPABASE_URL", "").strip().strip('"').strip("'")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY", "").strip().strip('"').strip("'")

DASHBOARD_USERNAME = os.environ.get("DASHBOARD_USERNAME", "admin").strip()
DASHBOARD_PASSWORD = os.environ.get("DASHBOARD_PASSWORD", "").strip()

if not DISCORD_TOKEN:
    raise RuntimeError("Missing DISCORD_TOKEN in environment variables.")
if not SUPABASE_URL or not SUPABASE_KEY:
    raise RuntimeError("Missing SUPABASE_URL or SUPABASE_KEY in environment variables.")
if not DASHBOARD_PASSWORD:
    raise RuntimeError(
        "Missing DASHBOARD_PASSWORD. Set a password in your Render environment variables."
    )

supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

app = Flask(__name__)

# Prefix used for custom-car data rows in the shop table.
CAR_META_PREFIX = "__CAR_META__:"


# ============================================================
# GAME DATA
# ============================================================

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
        "description": "Stream games and build a digital fanbase."
    },
    "developer": {
        "salary_min": 150,
        "salary_max": 450,
        "cooldown": 120,
        "description": "Write software, microcontroller projects, and Discord bots."
    }
}

RARITY_COLORS = {
    "COMMON": "#2ecc71",
    "UNCOMMON": "#1abc9c",
    "RARE": "#3498db",
    "EPIC": "#9b59b6",
    "LEGENDARY": "#f1c40f"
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
        "country": "JAPAN",
        "image_url": ""
    },
    "honda civic": {
        "name": "Honda Civic",
        "rarity": "COMMON",
        "color": "#2ecc71",
        "top_speed": 180,
        "accel": 12.0,
        "handling": 60,
        "braking": 60,
        "hp": 120,
        "drivetrain": "FWD",
        "weight": 1250,
        "flag": "🇯🇵",
        "country": "JAPAN",
        "image_url": ""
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
        "country": "JAPAN",
        "image_url": ""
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
        "country": "GERMANY",
        "image_url": ""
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
        "country": "JAPAN",
        "image_url": ""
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
        "country": "FRANCE",
        "image_url": ""
    }
}

FISH_CATALOG = [
    {"name": "Old Boot", "emoji": "🥾", "value": 5, "weight": 20},
    {"name": "Sardine", "emoji": "🐟", "value": 25, "weight": 35},
    {"name": "Clownfish", "emoji": "🐠", "value": 60, "weight": 25},
    {"name": "Pufferfish", "emoji": "🐡", "value": 120, "weight": 12},
    {"name": "Shark", "emoji": "🦈", "value": 350, "weight": 6},
    {"name": "Golden Whale", "emoji": "🐋", "value": 1000, "weight": 2}
]

FISH_COOLDOWNS = {}


# ============================================================
# GENERAL HELPERS
# ============================================================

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


def get_shop_rows():
    response = supabase.table("shop").select("*").execute()
    return response.data or []


def get_shop_items():
    """Return purchasable shop rows, excluding custom-car metadata rows."""
    return [
        row for row in get_shop_rows()
        if not str(row.get("name", "")).startswith(CAR_META_PREFIX)
    ]


def get_custom_car_catalog():
    custom_cars = {}
    for row in get_shop_rows():
        raw_name = str(row.get("name", ""))
        if not raw_name.startswith(CAR_META_PREFIX):
            continue
        try:
            payload = json.loads(raw_name[len(CAR_META_PREFIX):])
            car_name = str(payload.get("name", "")).strip()
            if car_name:
                custom_cars[car_name.lower()] = payload
        except (ValueError, TypeError, json.JSONDecodeError) as error:
            print(f"Skipping invalid custom-car metadata: {error}")
    return custom_cars


def get_all_cars_dict():
    cars = dict(CAR_CATALOG)
    cars.update(get_custom_car_catalog())
    return cars


def get_car_specs(item_name: str):
    if not item_name:
        return None
    return get_all_cars_dict().get(item_name.strip().lower())


def get_profile(user_id):
    uid = str(user_id)
    response = (
        supabase.table("users")
        .select("*")
        .eq("user_id", uid)
        .limit(1)
        .execute()
    )

    if not response.data:
        profile = {
            "user_id": uid,
            "wallet": 0,
            "bank": 0,
            "inventory": [],
            "job": "beggar",
            "last_work": 0
        }
        supabase.table("users").insert(profile).execute()
        return profile

    profile = response.data[0]
    if profile.get("job") not in JOBS_LIST:
        profile["job"] = "beggar"
    if not isinstance(profile.get("inventory"), list):
        profile["inventory"] = []
    return profile


def update_balance(user_id, wallet_change=0, bank_change=0):
    # The owner has unlimited money and does not need a database balance.
    if is_owner(user_id):
        return

    profile = get_profile(user_id)
    wallet = max(0, int(profile.get("wallet") or 0) + int(wallet_change))
    bank = max(0, int(profile.get("bank") or 0) + int(bank_change))

    supabase.table("users").update({
        "wallet": wallet,
        "bank": bank
    }).eq("user_id", str(user_id)).execute()


def add_to_inventory(user_id, item_name):
    profile = get_profile(user_id)
    inventory = list(profile.get("inventory") or [])
    inventory.append(item_name)

    supabase.table("users").update({
        "inventory": inventory
    }).eq("user_id", str(user_id)).execute()


def remove_items_from_inventory(user_id, items_to_remove):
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


def get_user_cars(user_id):
    all_cars = get_all_cars_dict()

    if is_owner(user_id):
        return list(all_cars.values())

    profile = get_profile(user_id)
    inventory = profile.get("inventory") or []
    owned = []
    seen = set()

    for item in inventory:
        specs = get_car_specs(item)
        if specs:
            car_name = str(specs.get("name", item))
            if car_name.lower() not in seen:
                owned.append(specs)
                seen.add(car_name.lower())

    if not owned:
        owned.append(all_cars["starter kart"])

    return owned


# ============================================================
# CAR EMBEDS AND GARAGE SWIPE VIEW
# ============================================================

def build_car_card_embed(car: dict, index: int = 0, total: int = 1):
    def bar(value, max_value):
        try:
            ratio = float(value) / float(max_value)
        except (TypeError, ValueError, ZeroDivisionError):
            ratio = 0
        filled = max(0, min(10, round(ratio * 10)))
        return "🟪" * filled + "⬛" * (10 - filled)

    accel_val = float(car.get("accel", 10.0))
    accel_score = max(0, min(100, int((14.0 - accel_val) * 9)))
    rarity = str(car.get("rarity", "COMMON")).upper()
    color_hex = str(car.get("color") or RARITY_COLORS.get(rarity, "#2ecc71"))

    try:
        embed_color = int(color_hex.replace("#", ""), 16)
    except ValueError:
        embed_color = 0x2ECC71

    embed = discord.Embed(
        title=f"{car.get('name', 'Unknown Car').upper()}\n`{rarity}`",
        color=embed_color
    )
    embed.description = (
        f"⏱️ **TOP SPEED:** `{car.get('top_speed', 0)} KM/H`\n"
        f"{bar(car.get('top_speed', 0), 430)}\n"
        f"🚀 **ACCELERATION:** `{accel_val} s (0-100)`\n"
        f"{bar(accel_score, 100)}\n"
        f"🛞 **HANDLING:** `{car.get('handling', 0)} / 100`\n"
        f"{bar(car.get('handling', 0), 100)}\n"
        f"🛑 **BRAKING:** `{car.get('braking', 0)} / 100`\n"
        f"{bar(car.get('braking', 0), 100)}\n\n"
        f"🐎 **HORSEPOWER:** `{car.get('hp', 0)} HP`\n"
        f"⚙️ **DRIVETRAIN:** `{car.get('drivetrain', 'N/A')}`\n"
        f"⚖️ **WEIGHT:** `{int(car.get('weight', 0)):,} KG`\n\n"
        f"⏱️ {car.get('top_speed', 0)} KM/H   •   "
        f"{car.get('flag', '🏁')} {str(car.get('country', 'IMPORT')).upper()}"
    )

    image_url = str(car.get("image_url", "")).strip()
    if image_url.startswith(("https://", "http://")):
        embed.set_image(url=image_url)

    embed.set_footer(text=f"Garage Slot {index + 1} of {total} • Use the buttons to browse")
    return embed


class GarageSwipeView(discord.ui.View):
    def __init__(self, user_id: int, cars: list):
        super().__init__(timeout=120)
        self.user_id = user_id
        self.cars = cars or [CAR_CATALOG["starter kart"]]
        self.index = 0
        self._update_buttons()

    def _update_buttons(self):
        disabled = len(self.cars) <= 1
        self.prev_button.disabled = disabled
        self.next_button.disabled = disabled

    async def _show_car(self, interaction: discord.Interaction, direction: int):
        if interaction.user.id != self.user_id:
            await interaction.response.send_message(
                "❌ Open your own /garage to browse your cars!",
                ephemeral=True
            )
            return

        self.index = (self.index + direction) % len(self.cars)
        self._update_buttons()
        embed = build_car_card_embed(self.cars[self.index], self.index, len(self.cars))
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="◀ Previous", style=discord.ButtonStyle.secondary)
    async def prev_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._show_car(interaction, -1)

    @discord.ui.button(label="Next ▶", style=discord.ButtonStyle.primary)
    async def next_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._show_car(interaction, 1)


# ============================================================
# WEBSITE SHOP MANAGER
# ============================================================

DASHBOARD_HTML = r"""
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Bot Shop & Garage Manager</title>
<style>
*{box-sizing:border-box}
body{font-family:system-ui,sans-serif;background:#1e1f22;color:#f2f3f5;max-width:900px;margin:35px auto;padding:0 18px}
h1,h2{color:#fff}
.card{background:#2b2d31;padding:20px;border-radius:12px;margin:18px 0}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px}
input,select{width:100%;padding:11px;border-radius:7px;border:1px solid #444;background:#1e1f22;color:white}
button{padding:10px 16px;border:0;border-radius:7px;font-weight:700;cursor:pointer}
.add{background:#5865f2;color:white}.car{background:#9b59b6;color:white}.remove{background:#da373c;color:white}
.item{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:12px 0;border-bottom:1px solid #444}
.item:last-child{border-bottom:0}.price{color:#2ecc71;font-weight:bold}
small{color:#b5bac1}
</style>
</head>
<body>
<h1>🛒 Discord Shop & Garage Manager</h1>

<section class="card">
<h2>➕ Add Regular Shop Item</h2>
<form method="post" class="grid">
<input type="hidden" name="action" value="add">
<input name="name" placeholder="Item name" required>
<input name="price" type="number" min="1" placeholder="Price" required>
<button class="add" type="submit">Add Item</button>
</form>
</section>

<section class="card">
<h2>🏎️ Add Car / Card</h2>
<form method="post" class="grid">
<input type="hidden" name="action" value="add_car">
<input name="name" placeholder="Car name" required>
<input name="price" type="number" min="1" placeholder="Shop price" required>
<select name="rarity">
<option>COMMON</option><option>UNCOMMON</option><option>RARE</option>
<option>EPIC</option><option>LEGENDARY</option>
</select>
<input name="top_speed" type="number" min="1" placeholder="Top speed (KM/H)" value="180">
<input name="accel" type="number" min="0.1" step="0.1" placeholder="0-100 seconds" value="12">
<input name="handling" type="number" min="0" max="100" placeholder="Handling" value="60">
<input name="braking" type="number" min="0" max="100" placeholder="Braking" value="60">
<input name="hp" type="number" min="1" placeholder="Horsepower" value="120">
<select name="drivetrain"><option>FWD</option><option>RWD</option><option>AWD</option></select>
<input name="weight" type="number" min="1" placeholder="Weight (KG)" value="1250">
<input name="flag" placeholder="Country flag" value="🏁">
<input name="country" placeholder="Country" value="IMPORT">
<input name="image_url" type="url" placeholder="Image URL (optional)">
<button class="car" type="submit">Add Car Card to Shop</button>
</form>
<small>Buying a car adds it to the buyer's /garage.</small>
</section>

<section class="card">
<h2>📦 Current Shop Items ({{ items|length }})</h2>
{% if items %}
{% for item in items %}
<div class="item">
<div><strong>{{ item.name }}</strong><br><span class="price">${{ "{:,}".format(item.price|int) }}</span></div>
<form method="post" onsubmit="return confirm('Remove this item?')">
<input type="hidden" name="action" value="remove">
<input type="hidden" name="item_name" value="{{ item.name }}">
<button class="remove" type="submit">Remove</button>
</form>
</div>
{% endfor %}
{% else %}
<p>No items currently in the shop.</p>
{% endif %}
</section>
</body>
</html>
"""


def dashboard_auth_required():
    auth = request.authorization
    if (
        not auth
        or not secrets.compare_digest(auth.username or "", DASHBOARD_USERNAME)
        or not secrets.compare_digest(auth.password or "", DASHBOARD_PASSWORD)
    ):
        return Response(
            "Login required",
            401,
            {"WWW-Authenticate": 'Basic realm="Bot Shop Manager"'}
        )
    return None


@app.after_request
def allow_discord_iframe(response):
    response.headers["Content-Security-Policy"] = (
        "frame-ancestors 'self' https://discord.com "
        "https://*.discord.com https://*.discordsays.com;"
    )
    response.headers.pop("X-Frame-Options", None)
    return response


@app.route("/", methods=["GET", "POST"])
def index():
    # Discord Activity support requires a separate activity frontend.
    if request.method == "GET" and request.args.get("frame_id"):
        return (
            "<h2>Discord Activity frontend not configured</h2>"
            "<p>Add your Activity page before enabling this route.</p>"
        ), 501

    auth_error = dashboard_auth_required()
    if auth_error:
        return auth_error

    if request.method == "POST":
        action = request.form.get("action", "")

        if action == "add":
            name = request.form.get("name", "").strip()
            price_text = request.form.get("price", "0").strip()

            if name and price_text.isdigit() and int(price_text) > 0:
                existing = next(
                    (row for row in get_shop_items()
                     if row.get("name", "").lower() == name.lower()),
                    None
                )
                if existing:
                    return "An item with that name already exists.", 400

                supabase.table("shop").insert({
                    "name": name,
                    "price": int(price_text)
                }).execute()

        elif action == "add_car":
            name = request.form.get("name", "").strip()
            price_text = request.form.get("price", "0").strip()

            if name and price_text.isdigit() and int(price_text) > 0:
                rarity = request.form.get("rarity", "COMMON").upper()
                if rarity not in RARITY_COLORS:
                    rarity = "COMMON"

                try:
                    car_meta = {
                        "name": name,
                        "rarity": rarity,
                        "color": RARITY_COLORS[rarity],
                        "top_speed": max(1, int(request.form.get("top_speed") or 180)),
                        "accel": max(0.1, float(request.form.get("accel") or 12.0)),
                        "handling": max(0, min(100, int(request.form.get("handling") or 60))),
                        "braking": max(0, min(100, int(request.form.get("braking") or 60))),
                        "hp": max(1, int(request.form.get("hp") or 120)),
                        "drivetrain": request.form.get("drivetrain", "FWD").upper(),
                        "weight": max(1, int(request.form.get("weight") or 1250)),
                        "flag": request.form.get("flag", "🏁").strip() or "🏁",
                        "country": request.form.get("country", "IMPORT").strip().upper() or "IMPORT",
                        "image_url": request.form.get("image_url", "").strip()
                    }
                except ValueError:
                    return "Invalid car statistics. Please check the number fields.", 400

                existing_item = next(
                    (row for row in get_shop_items()
                     if row.get("name", "").lower() == name.lower()),
                    None
                )
                if existing_item:
                    return "A shop item with that car name already exists.", 400

                # Remove previous metadata for this same custom car, if any.
                for row in get_shop_rows():
                    raw = str(row.get("name", ""))
                    if raw.startswith(CAR_META_PREFIX):
                        try:
                            old_meta = json.loads(raw[len(CAR_META_PREFIX):])
                            if old_meta.get("name", "").lower() == name.lower():
                                supabase.table("shop").delete().eq("name", raw).execute()
                        except (ValueError, TypeError):
                            pass

                supabase.table("shop").insert({
                    "name": CAR_META_PREFIX + json.dumps(car_meta),
                    "price": 0
                }).execute()
                supabase.table("shop").insert({
                    "name": name,
                    "price": int(price_text)
                }).execute()

        elif action == "remove":
            item_name = request.form.get("item_name", "").strip()
            if item_name:
                supabase.table("shop").delete().eq("name", item_name).execute()

                # Remove matching custom-car metadata too.
                for row in get_shop_rows():
                    raw = str(row.get("name", ""))
                    if raw.startswith(CAR_META_PREFIX):
                        try:
                            metadata = json.loads(raw[len(CAR_META_PREFIX):])
                            if metadata.get("name", "").lower() == item_name.lower():
                                supabase.table("shop").delete().eq("name", raw).execute()
                        except (ValueError, TypeError):
                            pass

        return redirect(url_for("index"))

    return render_template_string(DASHBOARD_HTML, items=get_shop_items())


@app.route("/health")
def health():
    return jsonify({"status": "ok"}), 200


# ============================================================
# DISCORD BOT SETUP AND COMMAND SYNC
# ============================================================

intents = discord.Intents.default()
intents.message_content = True

bot = commands.Bot(command_prefix="!", intents=intents)
_has_synced_on_ready = False


async def sync_all_commands():
    global_synced = await bot.tree.sync()

    # Copy global commands to each connected server for faster availability.
    for guild in bot.guilds:
        bot.tree.copy_global_to(guild=guild)
        await bot.tree.sync(guild=guild)

    return len(global_synced)


@bot.event
async def on_ready():
    global _has_synced_on_ready

    print(f"Logged in as {bot.user} (ID: {bot.user.id})")
    if _has_synced_on_ready:
        return

    try:
        count = await sync_all_commands()
        print(f"Synced {count} global command(s) to {len(bot.guilds)} server(s).")
        _has_synced_on_ready = True
    except Exception as error:
        print(f"Failed to sync commands: {error}")


@bot.command(name="sync")
async def sync_commands(ctx: commands.Context):
    if not is_owner(ctx.author.id):
        return
    if ctx.guild is None:
        await ctx.send("Use this command inside a server.")
        return

    bot.tree.copy_global_to(guild=ctx.guild)
    synced = await bot.tree.sync(guild=ctx.guild)
    await ctx.send(f"⚡ Synced {len(synced)} slash command(s) to this server.")


# ============================================================
# FISHING COMMANDS
# ============================================================

@bot.tree.command(name="fish", description="Catch a fish (60 second cooldown)")
async def fish(interaction: discord.Interaction):
    user_id = interaction.user.id
    now = time.time()
    cooldown = 60
    last_used = FISH_COOLDOWNS.get(user_id, 0)

    if not is_owner(user_id) and now - last_used < cooldown:
        remaining = max(1, int(cooldown - (now - last_used)))
        await interaction.response.send_message(
            f"⏳ Wait {remaining}s before fishing again.",
            ephemeral=True
        )
        return

    FISH_COOLDOWNS[user_id] = now
    caught = random.choices(
        FISH_CATALOG,
        weights=[fish_item["weight"] for fish_item in FISH_CATALOG],
        k=1
    )[0]

    add_to_inventory(user_id, caught["name"])

    embed = discord.Embed(
        title="🎣 Fishing Trip",
        description=(
            f"You caught {caught['emoji']} **{caught['name']}**!\n"
            f"💰 Estimated value: **${caught['value']:,}**\n\n"
            "Use `/sellfish` to sell your fish."
        ),
        color=0x1ABC9C
    )
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="sellfish", description="Sell all fish in your inventory")
async def sellfish(interaction: discord.Interaction):
    user_id = interaction.user.id
    profile = get_profile(user_id)
    inventory = profile.get("inventory") or []

    price_map = {item["name"]: item["value"] for item in FISH_CATALOG}
    emoji_map = {item["name"]: item["emoji"] for item in FISH_CATALOG}

    fish_to_sell = [item for item in inventory if item in price_map]
    if not fish_to_sell:
        await interaction.response.send_message(
            "🪣 You have no fish to sell. Use `/fish` first.",
            ephemeral=True
        )
        return

    total_earned = sum(price_map[item] for item in fish_to_sell)
    remove_items_from_inventory(user_id, fish_to_sell)
    update_balance(user_id, wallet_change=total_earned)

    lines = []
    for fish_name in sorted(set(fish_to_sell)):
        count = fish_to_sell.count(fish_name)
        subtotal = count * price_map[fish_name]
        lines.append(
            f"{emoji_map[fish_name]} {count}x {fish_name} — ${subtotal:,}"
        )

    embed = discord.Embed(
        title="💰 Fish Market",
        description="\n".join(lines) + f"\n\n**Total earned: ${total_earned:,}**",
        color=0x2ECC71
    )
    await interaction.response.send_message(embed=embed)


# ============================================================
# ECONOMY AND LEADERBOARD COMMANDS
# ============================================================

@bot.tree.command(name="balance", description="Check your wallet and bank")
async def balance(
    interaction: discord.Interaction,
    member: discord.Member = None
):
    target = member or interaction.user

    if is_owner(target.id):
        embed = discord.Embed(
            title=f"💳 {target.display_name}'s Balance",
            description="💵 Wallet: ∞\n🏦 Bank: ∞",
            color=0xF1C40F
        )
    else:
        profile = get_profile(target.id)
        embed = discord.Embed(
            title=f"💳 {target.display_name}'s Balance",
            description=(
                f"💵 Wallet: ${int(profile.get('wallet') or 0):,}\n"
                f"🏦 Bank: ${int(profile.get('bank') or 0):,}"
            ),
            color=0x3498DB
        )

    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="lb", description="Show the richest members")
async def lb(interaction: discord.Interaction):
    response = supabase.table("users").select("user_id, wallet, bank").execute()
    users = response.data or []

    leaderboard = []
    for row in users:
        uid = row.get("user_id")
        if not uid or is_owner(uid):
            continue
        total = int(row.get("wallet") or 0) + int(row.get("bank") or 0)
        leaderboard.append((int(uid), total))

    leaderboard.sort(key=lambda item: item[1], reverse=True)
    top_users = leaderboard[:10]

    if not top_users:
        await interaction.response.send_message("📉 No users on the leaderboard yet.")
        return

    medals = {1: "🥇", 2: "🥈", 3: "🥉"}
    lines = []

    for position, (uid, total) in enumerate(top_users, start=1):
        display_name = None

        if interaction.guild:
            member_obj = interaction.guild.get_member(uid)
            if member_obj:
                display_name = member_obj.display_name

        if not display_name:
            user_obj = bot.get_user(uid)
            if user_obj is None:
                try:
                    user_obj = await bot.fetch_user(uid)
                except (discord.NotFound, discord.HTTPException):
                    user_obj = None
            display_name = user_obj.display_name if user_obj else f"User {uid}"

        lines.append(f"{medals.get(position, f'#{position}')} {display_name} — ${total:,}")

    embed = discord.Embed(
        title="🏆 Richest Members Leaderboard",
        description="\n".join(lines),
        color=0xF1C40F
    )
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="work", description="Work your current job to earn money")
async def work(interaction: discord.Interaction):
    user_id = interaction.user.id
    profile = get_profile(user_id)
    job_name = profile.get("job", "beggar")
    job_info = JOBS_LIST.get(job_name, JOBS_LIST["beggar"])

    now = int(time.time())
    last_work = int(profile.get("last_work") or 0)
    cooldown = job_info["cooldown"]

    if not is_owner(user_id) and now - last_work < cooldown:
        remaining = cooldown - (now - last_work)
        await interaction.response.send_message(
            f"⏳ Wait {remaining}s before working again.",
            ephemeral=True
        )
        return

    earnings = random.randint(job_info["salary_min"], job_info["salary_max"])
    update_balance(user_id, wallet_change=earnings)
    update_work_timestamp(user_id)

    embed = discord.Embed(
        title=f"💼 Shift Complete ({job_name.title()})",
        description=f"{job_info['description']}\n\nYou earned **${earnings:,}**!",
        color=0x2ECC71
    )
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="job", description="Choose your job")
@app_commands.choices(role=[
    app_commands.Choice(name="Beggar ($10-$40 | 30s)", value="beggar"),
    app_commands.Choice(name="Gamer ($50-$150 | 60s)", value="gamer"),
    app_commands.Choice(name="Developer ($150-$450 | 120s)", value="developer")
])
async def job(interaction: discord.Interaction, role: app_commands.Choice[str]):
    set_user_job(interaction.user.id, role.value)
    await interaction.response.send_message(
        f"✅ You are now employed as a **{role.value.title()}**!",
        ephemeral=True
    )


@bot.tree.command(name="deposit", description="Deposit wallet money into your bank")
async def deposit(interaction: discord.Interaction, amount: int):
    if amount <= 0:
        await interaction.response.send_message(
            "❌ Enter an amount greater than zero.",
            ephemeral=True
        )
        return

    profile = get_profile(interaction.user.id)
    if is_owner(interaction.user.id):
        await interaction.response.send_message("Your balance is unlimited.")
        return
    if int(profile.get("wallet") or 0) < amount:
        await interaction.response.send_message(
            "❌ You do not have enough money in your wallet.",
            ephemeral=True
        )
        return

    update_balance(interaction.user.id, wallet_change=-amount, bank_change=amount)
    await interaction.response.send_message(f"🏦 Deposited **${amount:,}** into your bank.")


@bot.tree.command(name="withdraw", description="Withdraw bank money into your wallet")
async def withdraw(interaction: discord.Interaction, amount: int):
    if amount <= 0:
        await interaction.response.send_message(
            "❌ Enter an amount greater than zero.",
            ephemeral=True
        )
        return

    profile = get_profile(interaction.user.id)
    if is_owner(interaction.user.id):
        await interaction.response.send_message("Your balance is unlimited.")
        return
    if int(profile.get("bank") or 0) < amount:
        await interaction.response.send_message(
            "❌ You do not have enough money in your bank.",
            ephemeral=True
        )
        return

    update_balance(interaction.user.id, wallet_change=amount, bank_change=-amount)
    await interaction.response.send_message(f"💵 Withdrew **${amount:,}** into your wallet.")


@bot.tree.command(name="inventory", description="View your items and caught fish")
async def inventory(interaction: discord.Interaction):
    profile = get_profile(interaction.user.id)
    items = profile.get("inventory") or []

    if not items:
        await interaction.response.send_message("🎒 Your inventory is empty.")
        return

    fish_emojis = {item["name"]: item["emoji"] for item in FISH_CATALOG}
    car_keys = set(get_all_cars_dict().keys())
    lines = []

    for item in sorted(set(items), key=str.lower):
        count = items.count(item)
        if item.lower() in car_keys:
            prefix = "🏎️"
        else:
            prefix = fish_emojis.get(item, "📦")
        lines.append(f"{prefix} **{item}** x{count}")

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
        await interaction.response.send_message("🏪 The shop is currently empty.")
        return

    car_keys = set(get_all_cars_dict().keys())
    lines = []

    for item in items:
        name = str(item.get("name", "Unknown item"))
        tag = "🏎️ " if name.lower() in car_keys else "📦 "
        lines.append(f"{tag}**{name}** — ${int(item.get('price') or 0):,}")

    embed = discord.Embed(
        title="🏪 Item & Car Shop",
        description="\n".join(lines),
        color=0xE67E22
    )
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="buy", description="Buy an item or car from the shop")
async def buy(interaction: discord.Interaction, item_name: str):
    items = get_shop_items()
    match = next(
        (item for item in items
         if str(item.get("name", "")).lower() == item_name.strip().lower()),
        None
    )

    if not match:
        await interaction.response.send_message("❌ Item not found in the shop.", ephemeral=True)
        return

    user_id = interaction.user.id
    price = int(match.get("price") or 0)

    if not is_owner(user_id):
        profile = get_profile(user_id)
        if int(profile.get("wallet") or 0) < price:
            await interaction.response.send_message(
                f"❌ You need **${price:,}** in your wallet to buy {match['name']}.",
                ephemeral=True
            )
            return
        update_balance(user_id, wallet_change=-price)

    add_to_inventory(user_id, match["name"])
    if get_car_specs(match["name"]):
        message = f"🏎️ You bought **{match['name']}** for **${price:,}** and added it to /garage!"
    else:
        message = f"🎉 You bought **{match['name']}** for **${price:,}**!"
    await interaction.response.send_message(message)


@bot.tree.command(name="garage", description="Swipe through your owned cars")
async def garage(interaction: discord.Interaction):
    cars = get_user_cars(interaction.user.id)
    view = GarageSwipeView(interaction.user.id, cars)
    embed = build_car_card_embed(cars[0], 0, len(cars))
    await interaction.response.send_message(embed=embed, view=view)


@bot.tree.command(name="givemoney", description="Admin: give money to a user")
async def givemoney(
    interaction: discord.Interaction,
    member: discord.Member,
    amount: int
):
    if not can_manage_money(interaction):
        await interaction.response.send_message(
            "❌ You do not have permission to use this command.",
            ephemeral=True
        )
        return
    if amount <= 0:
        await interaction.response.send_message(
            "❌ Enter an amount greater than zero.",
            ephemeral=True
        )
        return

    update_balance(member.id, wallet_change=amount)
    await interaction.response.send_message(
        f"✅ Added **${amount:,}** to {member.mention}'s wallet."
    )


# ============================================================
# START FLASK AND DISCORD BOT
# ============================================================

def run_flask():
    port = int(os.environ.get("PORT", "10000"))
    app.run(host="0.0.0.0", port=port, use_reloader=False)


if __name__ == "__main__":
    flask_thread = threading.Thread(target=run_flask, daemon=True)
    flask_thread.start()
    bot.run(DISCORD_TOKEN)

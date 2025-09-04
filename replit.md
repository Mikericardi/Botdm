# BotD - Discord Salary Management Bot

## Overview
BotD is a Discord bot designed for managing faction duty tracking and salary calculations in a role-playing server. The bot automatically tracks duty submissions, calculates salaries, and generates Excel reports for different factions (police, medic, government, bengkel, resto, news).

## Current State
- **Status**: Fully functional and running
- **Framework**: Discord.py bot application
- **Platform**: Discord server integration
- **Database**: File-based JSON storage in `data` directory
- **Bot Name**: Bot test#0475 (connected successfully)

## Recent Changes
- **2025-09-03**: Initial import from GitHub repository Mikericardi/BotD
- **2025-09-03**: Fixed code indentation issues and import errors
- **2025-09-03**: Installed Discord bot dependencies (discord.py, xlsxwriter, python-dotenv)
- **2025-09-03**: Configured Discord bot workflow and environment variables
- **2025-09-03**: Successfully connected bot to Discord server
- **2025-09-04**: Fixed salary calculation issues - corrected faction detection and spelling errors
- **2025-09-04**: Added missing news faction configuration and resolved type checking errors
- **2025-09-04**: Updated duty data to fix unknown faction assignments
- **2025-09-04**: Added setfaction command for admin to change user factions
- **2025-09-04**: Added deleteuser command for removing players who left faction
- **2025-09-04**: Migrated from prefix commands (!) to slash commands (/) for better UX
- **2025-09-04**: Added dropdown selectors and ephemeral responses to prevent notification spam
- **2025-09-04**: Enhanced setfaction command to include rank parameter for one-step member setup

## Project Architecture

### Discord Bot (main.py)
- Discord.py bot with command prefix "!"
- Automatic duty tracking via image attachments in faction channels
- Admin commands for rank/salary management
- Automatic weekly Excel report generation
- Manual export functionality

### Bot Features
- **Automatic Duty Tracking**: Users post screenshots in designated faction channels
- **Faction Management**: Supports police, medic, government, bengkel, resto, news
- **Rank System**: 1-10 ranks with customizable salaries
- **Excel Reports**: Automated weekly salary reports with detailed breakdowns
- **Backup System**: Automatic data backups before major operations

### Slash Commands Available

**Salary Management:**
- `/help` - Show all available commands
- `/setrank user rank` - Set user rank only (Admin)
- `/setic user nama_ic` - Set in-character name (Admin)
- `/setfaction user faction rank` - Set user faction and rank simultaneously (Admin)
- `/setgaji faction rank total` - Set salary rates with dropdown (Admin)
- `/lihatgaji` - View salary configuration in embed format
- `/exportgaji` - Manual Excel export (Admin)
- `/deleteuser user` - Delete user data with backup (Admin)
- `/resetduty` - Reset duty data (Admin)

**Music Commands:**
- `/play url` - Play music from YouTube URL or search keywords
- `/skip` - Skip currently playing song
- `/leave` - Force bot to leave voice channel

### Data Storage
- **duty_data.json**: User profiles, ranks, and duty records
- **gaji_config.json**: Salary configuration per faction/rank
- **backups/**: Automatic data backups
- **exports/**: Generated Excel reports

### Dependencies
- discord.py 2.3.2 - Discord bot framework
- xlsxwriter 3.1.9 - Excel report generation
- python-dotenv 1.0.0 - Environment variable management

## Configuration
- **Environment Variables**: Discord token and channel IDs stored in `.env`
- **Faction Channels**: Designated channels for each faction's duty submissions
- **Export Channel**: Automated report delivery channel
- **Auto-Export**: Weekly Monday 00:00 automatic reports

## User Preferences
- Indonesian language interface for role-playing server
- Emoji-rich responses for better user engagement
- Automatic data backup before destructive operations
- Detailed Excel reports with professional formatting
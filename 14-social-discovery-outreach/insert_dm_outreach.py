import sqlite3, json
from datetime import datetime, timezone

with open(r'C:\Users\rotim\AppData\Local\hermes\skills\job-hunting\14-social-discovery-outreach\references\scan_results.json', 'r') as f:
    data = json.load(f)

dm_posts = data['classified_posts']['dm_instructions']
print(f'Found {len(dm_posts)} dm_instructions posts')

db_path = r'C:\Users\rotim\AppData\Local\hermes\skills\job-hunting\shared\applications.db'
conn = sqlite3.connect(db_path)
cursor = conn.cursor()

now = datetime.now(timezone.utc).isoformat()

for i, post in enumerate(dm_posts):
    url = post.get('post_url', '')
    title = post.get('title', '')
    body = post.get('body', '')
    author = post.get('author', '')
    source_platform = post.get('source_platform', 'n8n_community')
    cta_context = post.get('cta_context', '')
    
    combined = (title + ' ' + body).lower()
    
    company = None
    role_guess = None
    
    if 'solari' in combined or 'niuro' in combined:
        company = 'Solari'
        role_guess = 'GTM Engineer / Hiring Manager'
    elif 'meridian' in combined or 'water utilities' in combined:
        company = 'Meridian AI LLC'
        role_guess = 'BD / AI Implementation Consultant'
    elif 'beyondcreator' in combined or 'beyond creator' in combined:
        company = 'Beyond Creator'
        role_guess = 'Agency Operations & AI Systems Builder'
    else:
        company = source_platform.replace('_', ' ').title()
        role_guess = 'Hiring Manager'
    
    contact_display_name = author
    contact_handle = author
    contact_profile_url = f'https://community.n8n.io/u/{author.replace(" ", "-").lower()}' if author else ''
    
    if i == 0:
        body_draft = """Hi María José,

Your n8n community post about Solari hiring its first GTM Engineer caught my attention — Solari's cloud browsers and AI agent sandboxes are exactly the kind of infrastructure problem I've been solving.

As a product manager + AI automation engineer, I've built a Telegram trading signal bot with AI analysis, an RSS→LinkedIn AI agent, and used n8n-style automation for fintech workflows. I have 2-5 years growth/GTM experience at B2B developer tools companies, and I've sold to technical buyers (CTOs, platform leads, founding engineers).

The role sounds like a perfect match: owning the full sales cycle, building outbound/referral systems with n8n, Clay, Apollo, and Instantly. I'm particularly interested in how automation is core to the job — that's my sweet spot.

Would you be open to a 30-min chat this week? I'm based in the Africa timezone (UTC+1) and available any time.

Best regards,
Kenechukwu Oraelosi
+234 814 938 6184
oraelosikenny@gmail.com"""
    elif i == 1:
        body_draft = """Hi Shantel,

Your n8n community post about Meridian AI LLC's search for commission-based BD and AI implementation consultants stopped me cold — building workflow software for water utilities is a specific, meaningful problem.

As a product manager + AI automation engineer, I've built n8n workflows that integrate with AI agents, perform lead scoring, and automate client outreach. I have experience finding and closing clients, and investigating company workflows to advise on AI tool usage (n8n, Claude, custom automations).

I understand the uncertainty of pre-revenue work — I'd agree attribution and licensing up front, and we'd scope one clear deliverable with a stopping point. The unpaid portfolio-building AI engineering focus is attractive; I've built similar projects (Telegram trading signal bot, RSS→LinkedIn AI agent, web crawler for ML datasets) that could demonstrate value.

Would you be open to a quick call? I'm in the Africa timezone (UTC+1) and available this week. If the commission structure makes sense, I'd love to discuss how I could help find and close clients for Meridian.

Best regards,
Kenechukwu Oraelosi
+234 814 938 6184
oraelosikenny@gmail.com"""
    else:
        body_draft = """Hi Beyond Creator Team,

Your n8n community post about hiring an Agency Operations & AI Systems Builder (remote, part-time) caught my attention — Canada's first AI-powered marketing agency hiring for practical AI workflow integration is exactly the kind of role I've been preparing for.

As a product manager + AI automation engineer, I've built n8n workflows that keep priorities, deadlines and handoffs clear in Notion and Slack. I build useful AI workflows with n8n, APIs and webhooks. I write, debug and publish small applications, and I have good visual judgment and an understanding of marketing or creative production.

I'm available for 15 hours/week starting, with room to grow. I enjoy understanding how creative teams work and keeping projects moving. I've built personal AI projects and coordinated collaborative work. Clear English and some overlap with Toronto working hours matter to me — I'm in the Africa timezone (UTC+1).

Show me something I've built: a Telegram trading signal bot with AI analysis, an RSS→LinkedIn AI agent, and a web crawler for ML dataset creation. I'm also happy to share a demo and a code sample or published app.

Would you be open to a conversation? I'm available any time this week.

Best regards,
Kenechukwu Oraelosi
+234 814 938 6184
oraelosikenny@gmail.com"""
    
    char_count = len(body_draft)
    platform_char_limit = 20000
    hooks = f'["{contact_display_name}", "{cta_context}"]'
    
    cursor.execute('SELECT id FROM social_outreach WHERE source_url = ?', (url,))
    existing = cursor.fetchone()
    if existing:
        print(f'  SKIP (duplicate): {url}')
        continue
    
    cursor.execute('''
        INSERT INTO social_outreach VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (
        None,
        'social_listening_post',
        source_platform,
        url,
        'dm_instructions',
        cta_context,
        'n8n_community',
        contact_handle,
        contact_display_name,
        contact_profile_url,
        role_guess,
        company,
        'stranger',
        3,
        'manual_cued',
        now,
        'dm',
        f'Outreach: {title[:60]}',
        body_draft,
        hooks,
        char_count,
        platform_char_limit,
        None,
        0,
        0,
        'strict',
        'approval_pending',
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        now,
        None,
        None,
        None,
        None,
        None,
        None,
        0,
        0,
        None,
        None,
        None,
        0,
        0,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        0,
        0,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        0,
        0
    ))
    
    print(f'  INSERTED dm_instructions outreach {i+1}: {company} - {role_guess} ({url})')

conn.commit()
conn.close()
print(f'\nDone inserting dm_instructions outreach records')
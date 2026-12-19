import datetime
import io

import xlsxwriter

from . import minimal_intervals, scramble, utils
from .add_excel_info import add_excel_info
from .models import *

data_headers = (
    "Bib#",
    "LastName",
    "FirstName",
    "Team",
    "TeamCode",
    "City",
    "StateProv",
    "Category",
    "Age",
    "Gender",
    "License",
    "NatCode",
    "UCI ID",
    "Tag",
    "Tag2",  # These must be last.
)

category_headers = (
    "Category Type",
    "Name",
    "Gender",
    "Numbers",
    "Start Offset",
    "Race Laps",
    "Race Distance",
    "Race Minutes",
    "Publish",
    "Upload",
    "Series",
)

property_headers = (
    "Event Name",
    "Event Organizer",
    "Event City",
    "Event StateProv",
    "Event Country",
    "Event Date",
    "Scheduled Start",
    "TimeZone",
    "Race Number",
    "Race Discipline",
    "Enable RFID",
    "Distance Unit",
    "Time Trial",
    "RFID Option",
    "Min Possible Lap Time",
    "Use SFTP",
    "FTP Host",
    "FTP User",
    "FTP Password",
    "FTP Path",
    "FTP Upload During Race",
    "GATrackingID",
    "Road Race Finish Times",
    "No Data DNS",
    "Win and Out",
    "Event Long Name",
    "Email",
    "Google Maps API Key",
)


def get_number_range_str(numbers):
    # Combine consecutive numbers into range pairs.
    numbers = sorted(set(numbers))
    if len(numbers) <= 1:
        return ",".join("{}".format(n) for n in numbers)
    pairs = [[numbers[0], numbers[0]]]
    for n in numbers[1:]:
        if n == pairs[-1][1] + 1:
            pairs[-1][1] += 1
        else:
            pairs.append([n, n])
    return ",".join("{}".format(p[0]) if p[0] == p[1] else "{}-{}".format(*p) for p in pairs)


def get_subset_number_range_str(bib_all, bib_subset):
    bib_subset = sorted(bib_subset)
    if len(bib_subset) <= 1:
        return ",".join("{}".format(n) for n in bib_subset)
    bib_all = sorted(bib_all)

    bib_i = {bib: i for i, bib in enumerate(bib_all)}
    numbers = [bib_i[bib] for bib in bib_subset]
    pairs = [[numbers[0], numbers[0]]]
    for n in numbers[1:]:
        if n == pairs[-1][1] + 1:
            pairs[-1][1] += 1
        else:
            pairs.append([n, n])

    i_bib = {i: bib for i, bib in enumerate(bib_all)}
    return ",".join("{}".format(i_bib[p[0]]) if p[0] == p[1] else "{}-{}".format(i_bib[p[0]], i_bib[p[1]]) for p in pairs)


def get_gender_str(g):
    return ("Men", "Women", "Open")[g]


def safe_xl(v):
    if v is None or isinstance(v, (str, int, float, bool, datetime.datetime, datetime.date)):
        return v
    return "{}".format(v)


def write_row_data(ws, row, row_data, format=None):
    if format is None:
        for col, d in enumerate(row_data):
            ws.write(row, col, d)
    else:
        if isinstance(format, list):
            col_format = {col: f for col, f in enumerate(format)}
            default_format = None
        else:
            col_format = {}
            default_format = format

        for col, d in enumerate(row_data):
            f = col_format.get(col, default_format)
            if f is not None:
                ws.write(row, col, d, f)
            else:
                ws.write(row, col, d)
    return row + 1


def add_categories_page(wb, title_format, event):
    # ---------------------------------------------------------------------------------------------------
    # Category information.
    #
    ws = wb.add_worksheet("--CrossMgr-Categories")

    competition = event.competition
    participant_categories = set(
        Category.objects.filter(
            pk__in=Participant.objects.filter(competition=competition, role=Participant.Competitor)
            .order_by("category__pk")
            .values_list("category__pk", flat=True)
            .distinct()
        )
    )

    exclude_empty_categories = SystemInfo.get_exclude_empty_categories()

    # Get some more reasonable number ranges for the categories.
    def get_category_intervals():
        cat_sequence = []
        numbers = []
        for wave in event.get_wave_set().all():
            categories = set(c for c in wave.categories.all() if c in participant_categories) if exclude_empty_categories else wave.categories.all()
            categories = sorted(categories, key=lambda c: c.sequence)
            if not categories:
                continue
            participants = list(p for p in wave.get_participants_unsorted() if p.license_holder.is_eligible)
            for category in categories:
                numbers.append(set(p.bib for p in participants if p.category == category and p.bib))
                cat_sequence.append(category)

        intervals = [minimal_intervals.interval_to_str(i) for i in minimal_intervals.minimal_intervals(numbers)]
        return {c: i for c, i in zip(cat_sequence, intervals)}

    category_intervals = get_category_intervals()

    row = write_row_data(ws, 0, category_headers, title_format)
    for wave in event.get_wave_set().all():
        categories = set(c for c in wave.categories.all() if c in participant_categories) if exclude_empty_categories else wave.categories.all()
        categories = sorted(categories, key=lambda c: c.sequence)
        if not categories:
            continue

        wave_flag = getattr(wave, "rank_categories_together", False)
        component_flag = not wave_flag

        participants = list(p for p in wave.get_participants_unsorted() if p.license_holder.is_eligible)
        if len(categories) == 1:  # If only one category, do not output Component waves.
            for category in categories:
                row_data = [
                    "Wave",
                    category.code,
                    get_gender_str(category.gender),
                    # get_number_range_str( p.bib for p in participants if p.category == category and p.bib ),
                    category_intervals.get(category, ""),
                    "{}".format(getattr(wave, "start_offset", "")),
                    wave.laps if wave.laps else "",
                    competition.to_local_distance(wave.distance) if wave.distance else "",
                    getattr(wave, "minutes", None) or "",
                    True,
                    True,
                    True,
                ]
                row = write_row_data(ws, row, row_data)
        else:
            genders = list(set(c.gender for c in categories))
            row_data = [
                "Wave",
                wave.name,
                get_gender_str(2 if len(genders) != 1 else genders[0]),
                "",  # No ranges here - these come from the categories.
                "{}".format(getattr(wave, "start_offset", "")),
                wave.laps if wave.laps else "",
                competition.to_local_distance(wave.distance) if wave.distance else "",
                getattr(wave, "minutes", None) or "",
                wave_flag,
                wave_flag,
                wave_flag,
            ]
            row = write_row_data(ws, row, row_data)

            for category in categories:
                row_data = [
                    "Component",
                    category.code,
                    get_gender_str(category.gender),
                    category_intervals.get(category, ""),
                    "{}".format(getattr(wave, "start_offset", "")),
                    "",
                    "",
                    "",
                    component_flag,
                    component_flag,
                    component_flag,
                ]
                row = write_row_data(ws, row, row_data)

    bibs_all = None
    for category in event.get_custom_categories():
        if bibs_all is None:
            bibs_all = event.get_participants().exclude(bib__isnull=True).values_list("bib", flat=True)
        row_data = [
            "Custom",
            category.code,
            get_gender_str(category.gender),
            get_subset_number_range_str(bibs_all, category.get_bibs()),
            "",
            "",
            "",
            "",
            True,
            True,
            True,
        ]
        row = write_row_data(ws, row, row_data)


def add_properties_page(wb, title_format, event, raceNumber):
    competition = event.competition

    server_date_time = timezone.localtime(event.date_time)

    ws = wb.add_worksheet("--CrossMgr-Properties")
    row = write_row_data(ws, 0, property_headers, title_format)

    row_data = {
        "Event Name": "-".join((competition.name, event.name)),
        "Event Organizer": competition.organizer,
        "Event City": competition.city,
        "Event StateProv": competition.stateProv,
        "Event Country": competition.country,
        "Event Date": server_date_time.strftime("%Y-%m-%d"),
        "Scheduled Start": server_date_time.strftime("%H:%M"),
        "TimeZone": str(timezone.get_current_timezone()),
        "Race Number": raceNumber,
        "Race Discipline": competition.discipline.name,
        "Enable RFID": competition.using_tags,
        "Distance Unit": ["km", "miles"][competition.distance_unit],
        "Time Trial": event.event_type == 1,  # 1 == Time Trial
        "RFID Option": event.rfid_option,
        "Min Possible Lap Time": str(event.min_possible_lap_time),
        "Use SFTP": competition.use_sftp,
        "FTP Host": competition.ftp_host,
        "FTP User": competition.ftp_user,
        "FTP Password": scramble.encode(utils.removeDiacritic(competition.ftp_password)),
        "FTP Path": competition.ftp_path,
        "FTP Upload During Race": competition.ftp_upload_during_race,
        "GATrackingID": competition.ga_tracking_id,
        "Road Race Finish Times": event.road_race_finish_times,
        "No Data DNS": event.dnsNoData,
        "Win and Out": getattr(event, "win_and_out", False),
        "Event Long Name": "-".join([competition.long_name, event.name]) if competition.long_name else "",
        "Email": competition.organizer_email,
        "Google Maps API Key": competition.google_maps_api_key,
    }
    assert len(row_data) == len(property_headers)
    row = write_row_data(ws, row, [row_data[p] for p in property_headers])


def get_crossmgr_excel(event_mass_start):
    competition = event_mass_start.competition

    output = io.BytesIO()
    wb = xlsxwriter.Workbook(output, {"in_memory": True})

    title_format = wb.add_format(dict(bold=True))

    # ---------------------------------------------------------------------------------------------------
    # Competitor data
    #
    ws = wb.add_worksheet("Registration")

    table = [list(data_headers)] if competition.using_tags else [list(data_headers[:-2])]
    for p in event_mass_start.get_participants():
        h = p.license_holder
        row_data = [
            p.bib if p.bib else "",
            h.last_name,
            h.first_name,
            "{}".format(p.team_name),
            p.team.team_code if p.team else "",
            h.city,
            h.state_prov,
            p.category.code,
            competition.competition_age(h),
            get_gender_str(h.gender),
            h.license_code_export,
            h.nation_code,
            h.get_uci_id_text(),
        ]
        if competition.using_tags:
            row_data.extend([h.existing_tag, h.existing_tag2] if competition.use_existing_tags else [p.tag, p.tag2])

        table.append(row_data)

    # Remove empty columns.  Keep Bib column.
    for col in range(len(table[0]) - 1, 0, -1):
        if not any(table[row][col] for row in range(1, len(table))):
            for row in range(0, len(table)):
                del table[row][col]

    # Write the rider data.
    write_row_data(ws, 0, table[0], title_format)
    for row in range(1, len(table)):
        write_row_data(ws, row, table[row])

    table = None

    add_categories_page(wb, title_format, event_mass_start)

    raceNumber = 1
    for ms in competition.eventmassstart_set.all():
        if ms == event_mass_start:
            break
        raceNumber += 1
    add_properties_page(wb, title_format, event_mass_start, raceNumber)

    add_excel_info(wb)

    wb.close()
    return output.getvalue()


# ------------------------------------------------------------------------------------------------


def get_crossmgr_excel_tt(event_tt):
    competition = event_tt.competition

    output = io.BytesIO()
    wb = xlsxwriter.Workbook(output, {"in_memory": True})

    title_format = wb.add_format(dict(bold=True))
    time_format = wb.add_format(dict(num_format="h:mm:ss"))

    # ---------------------------------------------------------------------------------------------------
    # Competitor data
    #
    ws = wb.add_worksheet("Registration")

    table = [["StartTime"] + list(data_headers)] if competition.using_tags else [["StartTime"] + list(data_headers[:-2])]

    participants = list(event_tt.get_participants())
    start_times = {p: event_tt.get_start_time(p) for p in participants} if event_tt.create_seeded_startlist else {}

    def get_start_time(p):
        t = start_times.get(p, None)
        return t.total_seconds() if t is not None else 10000.0 * 60 * 24 * 24

    participants.sort(key=lambda p: (get_start_time(p), p.bib or 9999999))

    for p in participants:
        # Convert to Excel time which is a fraction of a day.
        start_time = start_times.get(p, None)
        h = p.license_holder
        row_data = [
            start_time.total_seconds() / (24.0 * 60.0 * 60.0) if start_time is not None else "",
            p.bib if p.bib else "",
            h.last_name,
            h.first_name,
            p.team.name if p.team else "",
            p.team.team_code if p.team else "",
            h.city,
            h.state_prov,
            p.category.code,
            competition.competition_age(h),
            get_gender_str(h.gender),
            h.license_code,
            h.nation_code,
            h.get_uci_id_text(),
        ]
        if competition.using_tags:
            row_data.extend([h.existing_tag, h.existing_tag2] if competition.use_existing_tags else [p.tag, p.tag2])

        table.append(row_data)

    # Remove empty columns.  Keep Bib and StartTime column.
    for col in range(len(table[0]) - 1, 1, -1):
        if not any(table[row][col] for row in range(1, len(table))):
            for row in range(0, len(table)):
                del table[row][col]

    # Write the rider data.
    write_row_data(ws, 0, table[0], title_format)
    format = [time_format]
    for row in range(1, len(table)):
        write_row_data(ws, row, table[row], format)

    table = None

    add_categories_page(wb, title_format, event_tt)

    raceNumber = 1 + competition.eventmassstart_set.all().count()
    for ms in competition.eventtt_set.all():
        if ms == event_tt:
            break
        raceNumber += 1
    add_properties_page(wb, title_format, event_tt, raceNumber)

    add_excel_info(wb)

    wb.close()
    return output.getvalue()

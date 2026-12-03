from denver_events.scenes import SCENES, scenes_for


def test_77_unique_scenes():
    assert len(SCENES) == 77 and len({s.key for s in SCENES}) == 77


def test_true_positives():
    assert "goth" in scenes_for("Requiem: A Goth DJ Dance Night")
    assert "anime" in scenes_for("Nan Desu Kan 29")
    assert "furry" in scenes_for("DenFur 2027")
    assert "ttrpg" in scenes_for("Dungeons & Dragons for Teens")
    assert "drag" in scenes_for("Drag Queen Bingo!")
    assert "queer" in scenes_for("Karaoke Night", "Lion's Lair")
    assert "dnb" in scenes_for("Drum & Bass Thursdays")
    assert "climbing" in scenes_for("Yoga + Climbing", "Movement Climbing Gym")


def test_ambiguous_words_only_count_in_titles():
    assert "house" not in scenes_for("Gingerbread House Party")
    assert "house" not in scenes_for("Trivia", "Bar", "great house music playing all night")
    assert "furry" not in scenes_for("Adoptable Puppy Yoga", "", "meet our furry friends")
    assert "kpop" not in scenes_for("ESL Class", "", "meets twice a week")
    assert "punk" not in scenes_for("ONE MORE TIME: A DAFT PUNK TRIBUTE PARTY")
    assert "indigenous" not in scenes_for("Free Cheese Bread", "", "Come dine with us at 1601 Navajo St")
    assert "bluegrass" not in scenes_for("Trivia at Bluegrass Lounge")
    assert "comics" not in scenes_for("Snap Crackle Poetry", "", "featuring local comics and poets")

from database import db


class Enrollment(db.Model):
    __tablename__ = 'english_enrollment'

    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), primary_key=True)
    level = db.Column(db.String(20), nullable=False)
    position = db.Column(db.Integer, nullable=False, default=0)
    zone = db.Column(db.String(64), nullable=False)
    hour = db.Column(db.Integer, nullable=False)
    reading_score = db.Column(db.Integer)
    writing_score = db.Column(db.Integer)
    writing_sample = db.Column(db.Text)


class Lesson(db.Model):
    __tablename__ = 'english_lesson'
    __table_args__ = (
        db.UniqueConstraint('user_id', 'position'),
        db.UniqueConstraint('user_id', 'issue_date'),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('english_enrollment.user_id'), nullable=False)
    position = db.Column(db.Integer, nullable=False)
    issue_date = db.Column(db.Date, nullable=False)
    content = db.Column(db.JSON, nullable=False)
    completed_at = db.Column(db.DateTime)
    completed_date = db.Column(db.Date)


class Attempt(db.Model):
    __tablename__ = 'english_attempt'

    id = db.Column(db.Integer, primary_key=True)
    lesson_id = db.Column(db.Integer, db.ForeignKey('english_lesson.id'), nullable=False, index=True)
    answer = db.Column(db.Text, nullable=False)
    feedback = db.Column(db.JSON(none_as_null=True))


class IeltsTest(db.Model):
    __tablename__ = 'english_ielts_test'
    __table_args__ = (db.UniqueConstraint('user_id', 'previous_id'),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    previous_id = db.Column(db.Integer, nullable=False)
    issue_date = db.Column(db.Date, nullable=False)
    started_at = db.Column(db.DateTime)
    content = db.Column(db.JSON(none_as_null=True))


class IeltsListeningTest(db.Model):
    __tablename__ = 'english_ielts_listening_test'
    __table_args__ = (db.UniqueConstraint('user_id', 'previous_id'),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    previous_id = db.Column(db.Integer, nullable=False)
    issue_date = db.Column(db.Date, nullable=False)
    started_at = db.Column(db.DateTime)
    content = db.Column(db.JSON(none_as_null=True))
    media_key = db.Column(db.String(80))
    duration = db.Column(db.Float)


class IeltsAttempt(db.Model):
    __tablename__ = 'english_ielts_attempt'
    __table_args__ = (db.Index('ix_english_ielts_user_prompt', 'user_id', 'prompt_key', 'id'),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    prompt_key = db.Column(db.String(64), nullable=False)
    answer = db.Column(db.Text, nullable=False)
    feedback = db.Column(db.JSON(none_as_null=True))


class VocabularyWord(db.Model):
    __tablename__ = 'english_vocabulary_word'
    __table_args__ = (
        db.UniqueConstraint('user_id', 'position'),
        db.UniqueConstraint('user_id', 'word'),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('english_enrollment.user_id'), nullable=False)
    position = db.Column(db.Integer, nullable=False)
    word = db.Column(db.String(32), nullable=False)
    definition = db.Column(db.String(280), nullable=False)
    example = db.Column(db.String(400), nullable=False)
    exercise = db.Column(db.String(400), nullable=False)
    completed = db.Column(db.Boolean, nullable=False, default=False)


class VocabularyPhonetic(db.Model):
    __tablename__ = 'english_vocabulary_phonetic'

    word_id = db.Column(db.Integer, db.ForeignKey('english_vocabulary_word.id'), primary_key=True)
    phonetic = db.Column(db.String(64), nullable=False)


class VocabularySentenceAttempt(db.Model):
    __tablename__ = 'english_vocabulary_attempt'
    __table_args__ = (db.Index('ix_english_vocab_attempt_user_word', 'user_id', 'word_id', 'id'),)

    id = db.Column(db.Integer, primary_key=True)
    word_id = db.Column(db.Integer, db.ForeignKey('english_vocabulary_word.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    sentence = db.Column(db.Text, nullable=False)
    feedback = db.Column(db.JSON(none_as_null=True))

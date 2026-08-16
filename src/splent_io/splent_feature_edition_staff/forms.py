from flask_wtf import FlaskForm
from wtforms import SubmitField


class SplentFeatureEditionStaffForm(FlaskForm):
    submit = SubmitField("Save splent_feature_edition_staff")

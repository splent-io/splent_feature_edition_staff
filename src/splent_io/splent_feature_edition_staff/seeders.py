"""Seeder for splent_feature_edition_staff.

Ships nothing: who staffs an edition is a live decision made in the admin,
not demo content. A product that wants seeded staff declares it in its own
seeders.py.
"""

from splent_framework.seeders.BaseSeeder import BaseSeeder


class EditionStaffSeeder(BaseSeeder):
    def run(self):
        return None

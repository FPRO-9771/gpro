"""Tests for SettingsService."""
import pytest

from web.services.settings_service import SettingsService
from web.models import Category, Material, MachineSettings, GeneralSettings, Tool
from web.services.errors import ConflictError, NotFoundError


class TestMaterialMethods:
    """Tests for material-related methods."""

    def test_get_all_materials_empty(self, app):
        """Test getting materials when none exist."""
        with app.app_context():
            materials = SettingsService.get_all_materials()
            assert materials == []

    def test_get_all_materials(self, app, sample_material):
        """Test getting all materials."""
        with app.app_context():
            materials = SettingsService.get_all_materials()
            assert len(materials) == 1
            assert materials[0].id == 'test_aluminum_0125'

    def test_get_material(self, app, sample_material):
        """Test getting a single material by ID."""
        with app.app_context():
            material = SettingsService.get_material('test_aluminum_0125')
            assert material is not None
            assert material.display_name == 'Test Aluminum 1/8"'
            assert material.form == 'sheet'

    def test_get_material_not_found(self, app):
        """Test getting a non-existent material."""
        with app.app_context():
            material = SettingsService.get_material('nonexistent')
            assert material is None

    def test_create_material(self, app):
        """Test creating a new material."""
        with app.app_context():
            data = {
                'id': 'new_material',
                'display_name': 'New Material',
                'base_material': 'polycarbonate',
                'form': 'sheet',
                'thickness': 0.25,
                'gcode_standards': {'drill': {'0.125': {'spindle_speed': 2000}}}
            }
            material = SettingsService.create_material(data)
            assert material.id == 'new_material'
            assert material.display_name == 'New Material'

            # Verify it's in database
            fetched = SettingsService.get_material('new_material')
            assert fetched is not None

    def test_update_material(self, app, sample_material):
        """Test updating a material."""
        with app.app_context():
            updated = SettingsService.update_material('test_aluminum_0125', {
                'display_name': 'Updated Name',
                'thickness': 0.25
            })
            assert updated is not None
            assert updated.display_name == 'Updated Name'
            assert updated.thickness == 0.25

    def test_update_material_not_found(self, app):
        """Test updating a non-existent material."""
        with app.app_context():
            result = SettingsService.update_material('nonexistent', {'display_name': 'Test'})
            assert result is None

    def test_delete_material(self, app, sample_material):
        """Test deleting a material."""
        with app.app_context():
            result = SettingsService.delete_material('test_aluminum_0125')
            assert result is True
            assert SettingsService.get_material('test_aluminum_0125') is None

    def test_delete_material_in_use(self, app, sample_part):
        """Test that materials in use cannot be deleted."""
        with app.app_context():
            result = SettingsService.delete_material('test_aluminum_0125')
            assert result is False
            # Material should still exist
            assert SettingsService.get_material('test_aluminum_0125') is not None


class TestMachineSettingsMethods:
    """Tests for machine settings methods."""

    def test_get_machine_settings_creates_default(self, app):
        """Test that get_machine_settings creates defaults if missing."""
        with app.app_context():
            settings = SettingsService.get_machine_settings()
            assert settings is not None
            assert settings.id == 1
            assert settings.name == 'OMIO CNC'
            assert settings.max_x == 15.0

    def test_get_machine_settings_existing(self, app, machine_settings):
        """Test getting existing machine settings."""
        with app.app_context():
            settings = SettingsService.get_machine_settings()
            assert settings.name == 'Test CNC'

    def test_update_machine_settings(self, app, machine_settings):
        """Test updating machine settings."""
        with app.app_context():
            updated = SettingsService.update_machine_settings({
                'name': 'Updated CNC',
                'max_x': 20.0,
                'supports_subroutines': False
            })
            assert updated.name == 'Updated CNC'
            assert updated.max_x == 20.0
            assert updated.supports_subroutines is False


class TestGeneralSettingsMethods:
    """Tests for general settings methods."""

    def test_get_general_settings_creates_default(self, app):
        """Test that get_general_settings creates defaults if missing."""
        with app.app_context():
            settings = SettingsService.get_general_settings()
            assert settings is not None
            assert settings.id == 1
            assert settings.safety_height == 0.5

    def test_get_general_settings_existing(self, app, general_settings):
        """Test getting existing general settings."""
        with app.app_context():
            settings = SettingsService.get_general_settings()
            assert settings.travel_height == 0.2

    def test_update_general_settings(self, app, general_settings):
        """Test updating general settings."""
        with app.app_context():
            updated = SettingsService.update_general_settings({
                'safety_height': 1.0,
                'spindle_warmup_seconds': 5
            })
            assert updated.safety_height == 1.0
            assert updated.spindle_warmup_seconds == 5


class TestToolMethods:
    """Tests for tool methods."""

    def test_get_all_tools_empty(self, app):
        """Test getting tools when none exist."""
        with app.app_context():
            tools = SettingsService.get_all_tools()
            assert tools == []

    def test_get_all_tools(self, app, sample_tool):
        """Test getting all tools."""
        with app.app_context():
            tools = SettingsService.get_all_tools()
            assert len(tools) == 1
            assert tools[0].tool_type == 'drill'

    def test_get_tools_by_type(self, app, sample_tool, sample_end_mill):
        """Test filtering tools by type."""
        with app.app_context():
            drills = SettingsService.get_tools_by_type('drill')
            assert len(drills) == 1
            assert drills[0].tool_type == 'drill'

            end_mills = SettingsService.get_tools_by_type('end_mill_1flute')
            assert len(end_mills) == 1

    def test_create_tool(self, app):
        """Test creating a new tool."""
        with app.app_context():
            tool = SettingsService.create_tool({
                'tool_type': 'drill',
                'size': 0.25,
                'size_unit': 'in',
                'description': '1/4" drill'
            })
            assert tool.id is not None
            assert tool.size == 0.25

    def test_delete_tool(self, app, sample_tool):
        """Test deleting a tool."""
        with app.app_context():
            tool_id = sample_tool.id
            result = SettingsService.delete_tool(tool_id)
            assert result is True

            # Verify deletion
            tools = SettingsService.get_all_tools()
            assert len(tools) == 0

    def test_delete_tool_not_found(self, app):
        """Test deleting non-existent tool."""
        with app.app_context():
            result = SettingsService.delete_tool(9999)
            assert result is False


class TestSeasonMethods:
    """Tests for season methods."""

    def test_no_seasons(self, app):
        assert SettingsService.get_seasons() == []
        assert SettingsService.get_current_season() is None

    def test_first_season_becomes_current(self, app):
        season = SettingsService.create_season('2027')
        assert SettingsService.get_current_season().id == season.id

    def test_later_seasons_do_not_become_current(self, app):
        first = SettingsService.create_season('2027')
        SettingsService.create_season('2028')
        assert SettingsService.get_current_season().id == first.id
        assert [s.name for s in SettingsService.get_seasons()] == ['2027', '2028']

    def test_create_season_rejects_a_name_in_use(self, app, season):
        with pytest.raises(ConflictError):
            SettingsService.create_season(' 2027 ')

    def test_set_current_season(self, app, season):
        other = SettingsService.create_season('2028')
        SettingsService.set_current_season(other.id)
        assert SettingsService.get_current_season().id == other.id

    def test_set_current_season_not_found(self, app):
        with pytest.raises(NotFoundError):
            SettingsService.set_current_season(999)

    def test_current_season_falls_back_to_the_latest(self, app, season, general_settings):
        """A season that exists but was never chosen (e.g. added by a migration)."""
        assert general_settings.current_season_id is None
        assert SettingsService.get_current_season().id == season.id


class TestCategoryMethods:
    """Tests for category methods."""

    def test_get_or_create_matches_ignoring_case(self, app, category):
        assert SettingsService.get_or_create_category(' drivetrain ').id == category.id
        assert Category.query.count() == 1

    def test_get_or_create_adds_a_new_category(self, app, category):
        from web.extensions import db
        created = SettingsService.get_or_create_category(' Shooter ')
        db.session.commit()
        assert created.name == 'Shooter'
        assert [c.name for c in SettingsService.get_categories()] == ['Drivetrain', 'Shooter']

    def test_rename_category(self, app, category):
        SettingsService.rename_category(category.id, 'Drive Base')
        assert SettingsService.get_categories()[0].name == 'Drive Base'

    def test_rename_category_can_change_only_case(self, app, category):
        assert SettingsService.rename_category(category.id, 'DRIVETRAIN').name == 'DRIVETRAIN'

    def test_rename_category_rejects_a_name_in_use(self, app, category):
        from web.extensions import db
        other = SettingsService.get_or_create_category('Shooter')
        db.session.commit()
        with pytest.raises(ConflictError):
            SettingsService.rename_category(other.id, 'drivetrain')

    def test_rename_category_not_found(self, app):
        with pytest.raises(NotFoundError):
            SettingsService.rename_category(999, 'Shooter')

from fractions import Fraction
import unittest
from v5_server.business import h08_canteen_business as canteen
from v5_server.business import h09_backhome_skills as skills
from v5_server.business.h08_canteen_business_rules import RULES_DOCUMENT as old
from v5_server.business.h09_dorm_skill_effects import owned_level


class BackhomeSkillTests(unittest.TestCase):
    def furniture(self):return [{'uid':uid,'level':3} for uid in old['furniture_uids']]

    def test_every_captured_npc_recipe_coefficient_is_exactly_preserved(self):
        for ident,food in old['recipes'].items():
            with self.subTest(food=ident):
                value=skills.canteen_coefficients({1:9601,2:9602,3:9603},self.furniture(),food)
                self.assertEqual(value['storage'],16000)
                self.assertEqual(value['tick_seconds'],47)
                self.assertEqual(value['popularity'],24000)
                self.assertEqual(value['cook_speed_percent'],-45)
                self.assertEqual(value['physical_per_tick'],Fraction(food['step_units'],old['physical_denominator']))
                self.assertEqual(value['price_per_dish'],Fraction(food['sell']*115,100))
                self.assertEqual(value['fatigue_per_tick'],{})

    def test_human_skill_respects_job_and_food_type_and_does_not_grant_ownership(self):
        # 1084: skill114 raises type4 price by5%; skill125 reduces own
        # fatigue by20% only when assigned chef(job1).
        food=next(row for row in old['recipes'].values() if row['cook_type']==4)
        chef=skills.canteen_coefficients({1:1084,2:9602,3:9603},self.furniture(),food)
        wrong_job=skills.canteen_coefficients({1:9601,2:1084,3:9603},self.furniture(),food)
        self.assertEqual(chef['cook_speed_percent'],-30)
        self.assertEqual(chef['fatigue_per_tick'],{1084:Fraction(1,25)})
        self.assertEqual(wrong_job['cook_speed_percent'],-30)
        self.assertEqual(wrong_job['fatigue_per_tick'],{1084:Fraction(1,20)})
        self.assertGreater(chef['price_per_dish'],wrong_job['price_per_dish'])
        food6=next(row for row in old['recipes'].values() if row['cook_type']==6)
        speed=skills.canteen_coefficients({1:1053,2:9602,3:9603},self.furniture(),food6)
        self.assertEqual(speed['cook_speed_percent'],-25)
        self.assertGreater(speed['physical_per_tick'],Fraction(6000,food6['cost_time']*130))

    def test_canteen_skills_activate_at_exact_form_levels_40_and_70(self):
        food=next(row for row in old['recipes'].values() if row['cook_type']==4)
        jobs={1:1084,2:9602,3:9603}
        furniture=self.furniture()
        coeff={level:skills.canteen_coefficients(
            jobs,furniture,food,levels={1084:level}) for level in (39,40,69,70)}
        missing=skills.canteen_coefficients(jobs,furniture,food,levels={})

        # Slot 1 (skill 114) is active at 40, while slot 2 (skill 125) waits until 70.
        self.assertEqual(missing['price_per_dish'],coeff[39]['price_per_dish'])
        self.assertEqual(missing['fatigue_per_tick'],{1084:Fraction(1,20)})
        self.assertEqual(coeff[39]['price_per_dish'],coeff[40]['price_per_dish']-Fraction(food['sell'],20))
        self.assertEqual(coeff[40]['price_per_dish'],coeff[69]['price_per_dish'])
        self.assertEqual(coeff[40]['fatigue_per_tick'],{1084:Fraction(1,20)})
        self.assertEqual(coeff[69]['fatigue_per_tick'],{1084:Fraction(1,20)})
        self.assertEqual(coeff[70]['fatigue_per_tick'],{1084:Fraction(1,25)})

    def test_selected_unowned_form_does_not_borrow_archive_form_level(self):
        own={'hero_info_list':[{'hero_base_info':{'id':1084,'level':70},'unlock':1}]}
        self.assertEqual(owned_level(own,1284),0)
        food=next(row for row in old['recipes'].values() if row['cook_type']==6)
        jobs={1:9601,2:9602,3:1284}
        level=owned_level(own,1284)
        unowned=skills.canteen_coefficients(jobs,self.furniture(),food,levels={1284:level})
        levelled=skills.canteen_coefficients(jobs,self.furniture(),food,levels={1284:70})
        self.assertEqual(unowned['fatigue_per_tick'],{1284:Fraction(1,20)})
        self.assertEqual(unowned['price_per_dish'],
                         skills.canteen_coefficients(jobs,self.furniture(),food,levels={1284:39})['price_per_dish'])
        self.assertGreater(levelled['price_per_dish'],unowned['price_per_dish'])

    def test_explicit_levels_do_not_change_npc_skill_coefficients(self):
        food=next(iter(old['recipes'].values()))
        jobs={1:9601,2:9602,3:9603}
        expected=skills.canteen_coefficients(jobs,self.furniture(),food)
        actual=skills.canteen_coefficients(jobs,self.furniture(),food,levels={})
        self.assertEqual(actual,expected)

    def test_missing_owned_level_is_closed_to_skills_in_the_human_projection(self):
        own={'hero_info_list':[{'hero_base_info':{'id':1084},'unlock':1}]}
        jobs={1:1084,2:9602,3:9603}
        levels=canteen._human_job_levels(own,jobs)
        self.assertEqual(levels,{1084:0})
        food=next(row for row in old['recipes'].values() if row['cook_type']==4)
        missing=skills.canteen_coefficients(jobs,self.furniture(),food,levels=levels)
        level39=skills.canteen_coefficients(jobs,self.furniture(),food,levels={1084:39})
        self.assertEqual(missing['price_per_dish'],level39['price_per_dish'])
        self.assertEqual(missing['fatigue_per_tick'],{1084:Fraction(1,20)})

    def test_invalid_job_and_furniture_does_not_default_to_another_model(self):
        food=next(iter(old['recipes'].values()))
        for jobs,furniture in (({1:9602},self.furniture()),({1:999999},self.furniture()),
                               ({1:True},self.furniture()),({1:9601},[{'uid':1,'level':4}])):
            with self.assertRaises(ValueError):skills.canteen_coefficients(jobs,furniture,food)


if __name__=='__main__':unittest.main()

--NGame = {
	NDefines.NGame.MUSIC_PLAYER_RECENTLY_PLAYED_SIZE = 60
	NDefines.NGame.GAME_SPEED_SECONDS = { 2.5, 2.0, 0.2, 0.1, 0.0 }
--NProduction = {
	NDefines.NProduction.CAPITULATE_STOCKPILES_RATIO = 0.50					--old 0.5
	NDefines.NProduction.ANNEX_STOCKPILES_RATIO = 0.35						--old 1
	NDefines.NProduction.BASE_FACTORY_START_EFFICIENCY_FACTOR = 10		--def 10
	NDefines.NProduction.BASE_FACTORY_MAX_EFFICIENCY_FACTOR = 50		--def 50
	NDefines.NProduction.EQUIPMENT_LEND_LEASE_WEIGHT_FACTOR = 0.001		--def 0.01
	NDefines.NProduction.EQUIPMENT_BASE_LEND_LEASE_WEIGHT = 0.25		--def 1.0
	NDefines.NProduction.EQUIPMENT_MODULE_ADD_XP_COST = 50				--def 5.0
	NDefines.NProduction.EQUIPMENT_MODULE_REPLACE_XP_COST = 60			--def 6.0
	NDefines.NProduction.EQUIPMENT_MODULE_CONVERT_XP_COST = 30			--def 3.0
	NDefines.NProduction.EQUIPMENT_MODULE_REMOVE_XP_COST = 10			--def 1.0
	NDefines.NProduction.LEND_LEASE_DELIVERY_TOTAL_DAYS = 15			--def 30
--NMarket = {
	NDefines.NMarket.MAX_CIV_FACTORIES_PER_CONTRACT = 75
--NIndustrialOrganisation = {
	NDefines.NIndustrialOrganisation.ASSIGN_DESIGN_TEAM_PP_COST_PER_DAY = 0.75	--def 0.1
	NDefines.NIndustrialOrganisation.FUNDS_FOR_SIZE_UP = 1000					--def 700
	NDefines.NIndustrialOrganisation.FUNDS_FOR_SIZE_UP_LEVEL_POW = 1.8			--def 1.8
	NDefines.NIndustrialOrganisation.FUNDS_FOR_SIZE_UP_LEVEL_FACTOR = 500		--def 100
	NDefines.NIndustrialOrganisation.DESIGN_TEAM_CHANGE_XP_COST = 50			--def 5
--NCountry = {
	NDefines.NCountry.BASE_MOBILIZATION_SPEED = 0.05
	NDefines.NCountry.BASE_MAX_COMMAND_POWER = 9999.0
	NDefines.NCountry.POLITICAL_POWER_CAP = 9999.0
	NDefines.NCountry.BASE_COMMAND_POWER_GAIN = 50
	NDefines.NCountry.STARTING_COMMAND_POWER = 250
	NDefines.NCountry.VP_TO_SUPPLY_BASE = 5								--def 1
	NDefines.NCountry.SUPPLY_BASE_MULT = 5								--def 1
	NDefines.NCountry.SUPPLY_BONUS_FROM_INPUT = 0.75					--def 0.25
	NDefines.NCountry.SUPPLY_PATH_MAX_DISTANCE = 30						--def 15
	NDefines.NCountry.VP_TO_SUPPLY_BONUS_CONVERSION = 0.1				--def 0.1
	NDefines.NCountry.REINFORCEMENT_MANPOWER_DELIVERY_SPEED = 15		--def 10.0
	NDefines.NCountry.REINFORCEMENT_DELIVERY_SPEED_MIN = 0.70				--def 0.6
--},

--NResistance = {
	NDefines.NResistance.GARRISON_MANPOWER_LOST_BY_ATTACK = 0.25		--def 0.03
	NDefines.NResistance.GARRISON_EQUIPMENT_LOST_BY_ATTACK = 0.25		--def 0.03
--},

--NOperatives = {
	NDefines.NOperatives.AGENCY_OPERATIVE_RECRUITMENT_TIME = 15			--def 30
	NDefines.NOperatives.CRYPTO_BASE_CRYPTO_LEVEL = 5000
	NDefines.NOperatives.CRYPTO_CRYPTO_LEVEL_PER_CRYPTO_UPGRADE = 1850
--},

--NAI = {
	NDefines.NAI.VARIANT_UPGRADE_MIN_XP = 50
	NDefines.NAI.DIPLOMACY_FACTION_PLAYER_JOIN = 50
	NDefines.NAI.DEPLOY_MIN_TRAINING_PEACE_FACTOR = 0.75
	NDefines.NAI.DIVISION_CREATE_MIN_XP = 50
	NDefines.NAI.VARIANT_UPGRADE_MIN_XP = 25
	NDefines.NAI.START_TRAINING_EQUIPMENT_LEVEL = 0.95					--def 0.9
	NDefines.NAI.STOP_TRAINING_EQUIPMENT_LEVEL = 0.50					--def 0.8
	NDefines.NAI.UPGRADE_DIVISION_RELUCTANCE = 3						--def 7
	NDefines.NAI.ATTACK_HEAVILY_DEFENDED_LIMIT = 0.70					--def 0.5
	NDefines.NAI.DEPLOY_MIN_TRAINING_PEACE_FACTOR = 0.50				--def 0.95
	NDefines.NAI.PLAN_ATTACK_MIN_ORG_FACTOR_LOW = 0.85							
	NDefines.NAI.PLAN_ATTACK_MIN_STRENGTH_FACTOR_LOW = 0.85						
	NDefines.NAI.PLAN_ATTACK_MIN_ORG_FACTOR_MED = 0.65							
	NDefines.NAI.PLAN_ATTACK_MIN_STRENGTH_FACTOR_MED = 0.65	
	NDefines.NAI.PLAN_ATTACK_MIN_ORG_FACTOR_HIGH = 0.5		
	NDefines.NAI.PLAN_ATTACK_MIN_STRENGTH_FACTOR_HIGH = 0.5	
	NDefines.NAI.PLAN_FACTION_STRONG_TO_EXECUTE = 0.65 --0.80	0.60		       
	NDefines.NAI.ORG_UNIT_STRONG = 0.75												
	NDefines.NAI.STR_UNIT_STRONG = 0.75												
	NDefines.NAI.PLAN_FACTION_NORMAL_TO_EXECUTE = 0.65
	NDefines.NAI.ORG_UNIT_NORMAL = 0.6 --6												
	NDefines.NAI.STR_UNIT_NORMAL = 0.6 --6												
	NDefines.NAI.PLAN_FACTION_WEAK_TO_ABORT = 0.5 --0.50		0.65		        
	NDefines.NAI.ORG_UNIT_WEAK = 0.45 --0.45												
	NDefines.NAI.STR_UNIT_WEAK = 0.4 --0.45												
	NDefines.NAI.PLAN_AVG_PREPARATION_TO_EXECUTE = 0.5				           
	NDefines.NAI.AI_FRONT_MOVEMENT_FACTOR_FOR_READY = 0.5			                
	NDefines.NAI.PLAN_ACTIVATION_MAJOR_WEIGHT_FACTOR = 1		                    
	NDefines.NAI.PLAN_ACTIVATION_PLAYER_WEIGHT_FACTOR = 1 		                
	NDefines.NAI.PLAN_MIN_SIZE_FOR_FALLBACK = 5000					                
	NDefines.NAI.RESEARCH_BASE_DAYS = 120
	--NDefines.NAI.DIPLOMATIC_PRESSURE_MAX_AI_ACCEPTANCE_SCORE_INCREASE = 100
--},

--NMilitary = {
	NDefines.NMilitary.PLAN_EXECUTE_RUSH = -10
	NDefines.NMilitary.FIELD_EXPERIENCE_MAX_PER_DAY = 999
	NDefines.NMilitary.CORPS_COMMANDER_DIVISIONS_CAP = 150
	NDefines.NMilitary.FIELD_MARSHAL_DIVISIONS_CAP = -1
	NDefines.NMilitary.FIELD_MARSHAL_ARMIES_CAP = 10
	NDefines.NMilitary.COMBAT_VALUE_ORG_IMPORTANCE = 1					--old def 1
	NDefines.NMilitary.COMBAT_VALUE_STR_IMPORTANCE = 0.50				--old def 1
	NDefines.NMilitary.LAND_COMBAT_ORG_DICE_SIZE = 1					--old 1.5 def 4	#kougeki
	NDefines.NMilitary.LAND_COMBAT_STR_DICE_SIZE = 1					--old 2.0 def 2	#syoumou
	NDefines.NMilitary.LAND_COMBAT_ORG_DAMAGE_MODIFIER = 0.0007			--old 0.02 def 0.053 #kougeki
	NDefines.NMilitary.LAND_COMBAT_STR_DAMAGE_MODIFIER = 0.0007			--old 0.02 def 0.05 #syoumou
	NDefines.NMilitary.ATTRITION_DAMAGE_ORG = 0.060						--old 0.01 def 0.1
	NDefines.NMilitary.ATTRITION_EQUIPMENT_LOSS_CHANCE = 0.18			--old 0.01	def 0.1
	NDefines.NMilitary.ATTRITION_EQUIPMENT_PER_TYPE_LOSS_CHANCE = 0.11	--old 0.004 def 0.1
	NDefines.NMilitary.BASE_CHANCE_TO_AVOID_HIT = 0.9					--def 90
	NDefines.NMilitary.CHANCE_TO_AVOID_HIT_AT_NO_DEF = 0.6				--def 0.60 old 0.40
	NDefines.NMilitary.LAND_COMBAT_STR_ARMOR_ON_SOFT_DICE_SIZE = 1		--def 2
	NDefines.NMilitary.LAND_COMBAT_ORG_ARMOR_ON_SOFT_DICE_SIZE = 3		--def 6
	NDefines.NMilitary.LAND_COMBAT_STR_ARMOR_DEFLECTION_FACTOR = 0.30	--def 0.5
	NDefines.NMilitary.LAND_COMBAT_ORG_ARMOR_DEFLECTION_FACTOR = 0.30	--def 0.5
	NDefines.NMilitary.EQUIPMENT_COMBAT_LOSS_FACTOR  = 0.70				--old 0.20 def 0.70
	NDefines.NMilitary.TRAINING_ORG  = 0.2								--def 0.2
	NDefines.NMilitary.STRATEGIC_SPEED_BASE  = 20						--def 10 saihaiti
	NDefines.NMilitary.STRATEGIC_REDEPLOY_ORG_RATIO  = 0.2				--def 0.1 saihaiti
	NDefines.NMilitary.TRAINING_ATTRITION  = 0.15					--def 0.2
	NDefines.NMilitary.LAND_AIR_COMBAT_STR_DAMAGE_MODIFIER  = 0.20		--def 0.04
	NDefines.NMilitary.LAND_AIR_COMBAT_ORG_DAMAGE_MODIFIER  = 0.20		--def 0.04
	NDefines.NMilitary.AIR_SUPPORT_BASE  = 0.40							--def 0.25
	NDefines.NMilitary.PARACHUTE_COMPLETE_ORG  = 0.50					--def 0.1
	NDefines.NMilitary.BASE_COMBAT_WIDTH = 120							--def 80
	NDefines.NMilitary.BASE_DIVISION_BRIGADE_GROUP_COST = 1000			--def 20
	NDefines.NMilitary.BASE_DIVISION_BRIGADE_CHANGE_COST = 250			--def 5
	NDefines.NMilitary.BASE_DIVISION_SUPPORT_SLOT_COST = 500			--def 10
	NDefines.NMilitary.UNIT_DIGIN_CAP = 50								--def 5
	NDefines.NMilitary.UNIT_DIGIN_SPEED = 5								--def 5
---------------------------
	NDefines.NMilitary.WAR_SCORE_LOSSES_RATIO  = 0.005						--def 0.1
	NDefines.NMilitary.WAR_SCORE_AIR_WORTH  = 0.10							--def 0.05
	NDefines.NMilitary.WAR_SCORE_AIR_WORTH_CAP  = 1500						--def 1000
	NDefines.NMilitary.WARSCORE_GAIN_FOR_SUNK_SHIP_MANPOWER_FACTOR  = 2			--def 0.0002
	NDefines.NMilitary.WARSCORE_GAIN_FOR_SUNK_SHIP_PRODUCTION_COST_FACTOR  = 4	--def 0.0004
	NDefines.NMilitary.FIELD_MARSHAL_XP_RATIO = 0.75
	NDefines.NMilitary.UNIT_EXPERIENCE_PER_TRAINING_DAY = 0.5
	NDefines.NMilitary.TRAINING_EXPERIENCE_SCALE = 40
	NDefines.NMilitary.TRAINING_MAX_DAILY_COUNTRY_EXP = 100
	
	NDefines.NMilitary.UNIT_EXPERIENCE_PER_COMBAT_HOUR = 0.0005				---def 0.0001
	NDefines.NMilitary.LEND_LEASE_FIELD_EXPERIENCE_SCALE = 0.050				--def 0.005
	
	NDefines.NMilitary.ARMY_LEADER_XP_GAIN_PER_UNIT_IN_COMBAT = 0.5	--old 1.25
	NDefines.NMilitary.MAX_RELATIVE_COMBAT_DAMAGE_TO_MODIFY_XP = 3
	NDefines.NMilitary.UNIT_LEADER_ASSIGN_TRAIT_COST = 100.0
	NDefines.NMilitary.MAX_ARMY_EXPERIENCE = 9999
	NDefines.NMilitary.MAX_NAVY_EXPERIENCE = 9999
	NDefines.NMilitary.MAX_AIR_EXPERIENCE = 9999
--
	--NDefines.NMilitary.TRAINING_MAX_LEVEL = 10
	--NDefines.NMilitary.DEPLOY_TRAINING_MAX_LEVEL = 5
	--NDefines.NMilitary.UNIT_EXP_LEVELS = {0.02,	0.04,	0.06,	0.08,	0.1,	0.14,	0.18,	0.22,	0.26,	0.3,	0.39,	0.48,	0.57,	0.66,	0.75,	0.78,	0.81,	0.84,	0.87,	0.9}		-- Experience needed to progress to the next level
	NDefines.NMilitary.EXPERIENCE_COMBAT_FACTOR = 0.10
	NDefines.NMilitary.ARMY_EXP_BASE_LEVEL = 3
	NDefines.NMilitary.UNIT_LEADER_MODIFIER_COOLDOWN_ON_GROUP_CHANGE = 0
--},

--NAir = {
	NDefines.NAir.BASE_KAMIKAZE_DAMAGE = 3.00
	--NDefines.NAir.ACE_WING_SIZE = 700									--def 100
	NDefines.NAir.HOURS_DELAY_AFTER_EACH_COMBAT = 1.5					--def 4
	NDefines.NAir.NAVAL_STRIKE_DAMAGE_TO_STR = 1.00						--def 2
	NDefines.NAir.NAVAL_STRIKE_DAMAGE_TO_ORG = 1.50						--def 2.5
	NDefines.NAir.AIR_WING_BOMB_DAMAGE_FACTOR = 20						--def 2
	NDefines.NAir.AIR_WING_XP_AIR_VS_AIR_COMBAT_GAIN = 0.03
	NDefines.NAir.AIR_WING_COUNTRY_XP_FROM_TRAINING_FACTOR = 0.50
	
	NDefines.NMilitary.FIELD_EXPERIENCE_MAX_PER_DAY = 250
	NDefines.NAir.FIELD_EXPERIENCE_MAX_PER_DAY = 250
	NDefines.NNavy.FIELD_EXPERIENCE_MAX_PER_DAY = 250
	--NDefines.NNavy.AIR_MORE_GROUND_CREWS_COST = 1000
	--NDefines.NAir.AIR_WING_XP_LEVELS = { 20, 40, 60, 80, 100, 140, 180, 220, 260, 300, 380, 460, 640, 620, 700, 740, 780, 820, 860, 900 }
--},

--NNavy = {
	NDefines.NNavy.CARRIER_STACK_PENALTY = 30							--def 4
	NDefines.NNavy.CARRIER_STACK_PENALTY_EFFECT = 0.60					--def 0.20
	NDefines.NNavy.TRAINING_DAILY_COUNTRY_EXP_FACTOR = 0.025
	NDefines.NNavy.TRAINING_MAX_DAILY_COUNTRY_EXP = 100
	NDefines.NNavy.NAVAL_INVASION_PREPARE_HOURS = 100		--168
--},

--NPolitics = {
	NDefines.NPolitics.BASE_POLITICAL_POWER_INCREASE = 1.0
--},

--NBuildings = {
	NDefines.NBuildings.MAX_SHARED_SLOTS = 1000							--old 50
	NDefines.NBuildings.AIRBASE_CAPACITY_MULT = 1000
	NDefines.NBuildings.NAVALBASE_REPAIR_MULT = 0.30					--old0.05
	NDefines.NBuildings.SUPPLY_ROUTE_RESOURCE_BONUS = 0.6				--old0.2
--},

--NFocus = {
	NDefines.NFocus.FOCUS_POINT_DAYS = 5
--},


	
--},


--}
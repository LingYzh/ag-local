"""Pinned VehicleBall tables from the fixed PC client and APC 5.0.5."""

UPSTREAM_JSON = r"""{
  "activity_id": 4243101,
  "parent_activity": 4210001,
  "limited_activities": [
    4200401,
    4200402,
    4200403,
    4200404
  ],
  "limited_tasks": [
    150528,
    150529,
    150530,
    50102001,
    50102002,
    50102003,
    50102004,
    50103001,
    50103002,
    50103003,
    50103004,
    50103005,
    50103006,
    50104001,
    50104002,
    50104003,
    50104004,
    50104005,
    50105001,
    50105002,
    50105003,
    50105004,
    50105005,
    50108002
  ],
  "stages": {
    "50101": {
      "activity_id": 4243101,
      "unlock_vehicle": 50112,
      "unlock_skill": 50121,
      "ult_progress": 1
    },
    "50102": {
      "activity_id": 4243101,
      "unlock_vehicle": 50113,
      "unlock_skill": 50122,
      "ult_progress": 2
    },
    "50103": {
      "activity_id": 4243101,
      "unlock_vehicle": 0,
      "unlock_skill": 50123,
      "ult_progress": 3
    },
    "50104": {
      "activity_id": 4243101,
      "unlock_vehicle": 0,
      "unlock_skill": 0,
      "ult_progress": 0
    }
  },
  "vehicles": {
    "50111": {
      "type": 1,
      "unlock_stage": 0
    },
    "50112": {
      "type": 1,
      "unlock_stage": 50101
    },
    "50113": {
      "type": 1,
      "unlock_stage": 50102
    },
    "50121": {
      "type": 2,
      "unlock_stage": 50101
    },
    "50122": {
      "type": 2,
      "unlock_stage": 50102
    },
    "50123": {
      "type": 2,
      "unlock_stage": 50103
    }
  },
  "buffs": {
    "1001": {
      "type": 1,
      "reward": [
        1,
        10
      ]
    },
    "1002": {
      "type": 1,
      "reward": [
        1,
        10
      ]
    },
    "1003": {
      "type": 1,
      "reward": [
        1,
        10
      ]
    },
    "1004": {
      "type": 1,
      "reward": [
        1,
        10
      ]
    },
    "2001": {
      "type": 2,
      "reward": [
        1,
        10
      ]
    },
    "2002": {
      "type": 2,
      "reward": [
        1,
        10
      ]
    },
    "2003": {
      "type": 2,
      "reward": [
        1,
        10
      ]
    },
    "2004": {
      "type": 2,
      "reward": [
        1,
        10
      ]
    },
    "2005": {
      "type": 2,
      "reward": [
        1,
        10
      ]
    },
    "3001": {
      "type": 3,
      "reward": [
        1,
        10
      ]
    },
    "3002": {
      "type": 3,
      "reward": [
        1,
        10
      ]
    },
    "3003": {
      "type": 3,
      "reward": [
        1,
        10
      ]
    },
    "3004": {
      "type": 3,
      "reward": [
        1,
        10
      ]
    },
    "3005": {
      "type": 3,
      "reward": [
        1,
        10
      ]
    },
    "4001": {
      "type": 4,
      "reward": [
        1,
        10
      ]
    },
    "4002": {
      "type": 4,
      "reward": [
        1,
        10
      ]
    },
    "5001": {
      "type": 5,
      "reward": []
    },
    "5002": {
      "type": 5,
      "reward": []
    },
    "5004": {
      "type": 5,
      "reward": []
    }
  },
  "sources": {
    "decompiled_v2/x64/game/config/mergeballstagecfg.lua": "ca9fef9bcb4ca405c90277657af233f8cef7fe441f9abc5b00cb01204600563f",
    "decompiled_v2/x64/game/config/mergeballvehiclecfg.lua": "69207c8570baa78b9e782c5a7a271d13b2d7f49ee9cec89b2c56bf23612a7337",
    "decompiled_v2/x64/game/config/mergeballbuffcfg.lua": "8a6bbb8dc4dc80be3667c0cf7357288808f29fda1ced37dbc02d30a53bf42e9a",
    "v5_server/data/activity_content_cfg.json": "2bc2b4e43e2f247912b4eaec092ceacd51097f975c0efc53ab2240d5c935a2cc"
  }
}
""".replace("\n", "\r\n")

CLIENT_JSON = r"""{
  "source_bundle": "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019",
  "schema": "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0",
  "activity": 4243101,
  "apc_commit": "9702320e9e33bae80e06d411d55520b2bdec2584",
  "stages": {
    "50101": {
      "activity_id": 4243101,
      "unlock_vehicle": 50112,
      "unlock_skill": 50121,
      "ult_progress": 1
    },
    "50102": {
      "activity_id": 4243101,
      "unlock_vehicle": 50113,
      "unlock_skill": 50122,
      "ult_progress": 2
    },
    "50103": {
      "activity_id": 4243101,
      "unlock_vehicle": 0,
      "unlock_skill": 50123,
      "ult_progress": 3
    },
    "50104": {
      "activity_id": 4243101,
      "unlock_vehicle": 0,
      "unlock_skill": 0,
      "ult_progress": 0
    }
  },
  "vehicles": {
    "50111": {
      "type": 1,
      "unlock_stage": 0
    },
    "50112": {
      "type": 1,
      "unlock_stage": 50101
    },
    "50113": {
      "type": 1,
      "unlock_stage": 50102
    },
    "50121": {
      "type": 2,
      "unlock_stage": 50101
    },
    "50122": {
      "type": 2,
      "unlock_stage": 50102
    },
    "50123": {
      "type": 2,
      "unlock_stage": 50103
    }
  },
  "buffs": {
    "1001": {
      "type": 1,
      "reward": [
        1,
        10
      ]
    },
    "1002": {
      "type": 1,
      "reward": [
        1,
        10
      ]
    },
    "1003": {
      "type": 1,
      "reward": [
        1,
        10
      ]
    },
    "1004": {
      "type": 1,
      "reward": [
        1,
        10
      ]
    },
    "2001": {
      "type": 2,
      "reward": [
        1,
        10
      ]
    },
    "2002": {
      "type": 2,
      "reward": [
        1,
        10
      ]
    },
    "2003": {
      "type": 2,
      "reward": [
        1,
        10
      ]
    },
    "2004": {
      "type": 2,
      "reward": [
        1,
        10
      ]
    },
    "2005": {
      "type": 2,
      "reward": [
        1,
        10
      ]
    },
    "3001": {
      "type": 3,
      "reward": [
        1,
        10
      ]
    },
    "3002": {
      "type": 3,
      "reward": [
        1,
        10
      ]
    },
    "3003": {
      "type": 3,
      "reward": [
        1,
        10
      ]
    },
    "3004": {
      "type": 3,
      "reward": [
        1,
        10
      ]
    },
    "3005": {
      "type": 3,
      "reward": [
        1,
        10
      ]
    },
    "4001": {
      "type": 4,
      "reward": [
        1,
        10
      ]
    },
    "4002": {
      "type": 4,
      "reward": [
        1,
        10
      ]
    },
    "5001": {
      "type": 5,
      "reward": []
    },
    "5002": {
      "type": 5,
      "reward": []
    },
    "5004": {
      "type": 5,
      "reward": []
    }
  },
  "resident_tasks": [
    50101001,
    50101002,
    50101003,
    50101004
  ],
  "tasks": {
    "50101001": {
      "type": 3002,
      "activity_id": 4243101,
      "condition": 422001,
      "pre_id": 0,
      "need": 1,
      "additional_parameter": [
        50101
      ],
      "reward": [
        [
          1,
          80
        ],
        [
          40104,
          10
        ],
        [
          2,
          100000
        ]
      ]
    },
    "50101002": {
      "type": 3002,
      "activity_id": 4243101,
      "condition": 422001,
      "pre_id": 0,
      "need": 1,
      "additional_parameter": [
        50102
      ],
      "reward": [
        [
          1,
          80
        ],
        [
          40104,
          10
        ],
        [
          2,
          100000
        ]
      ]
    },
    "50101003": {
      "type": 3002,
      "activity_id": 4243101,
      "condition": 422001,
      "pre_id": 0,
      "need": 1,
      "additional_parameter": [
        50103
      ],
      "reward": [
        [
          1,
          80
        ],
        [
          40104,
          10
        ],
        [
          2,
          100000
        ]
      ]
    },
    "50101004": {
      "type": 3002,
      "activity_id": 4243101,
      "condition": 422001,
      "pre_id": 0,
      "need": 1,
      "additional_parameter": [
        50104
      ],
      "reward": [
        [
          1,
          80
        ],
        [
          40104,
          10
        ],
        [
          2,
          100000
        ]
      ]
    },
    "50102001": {
      "type": 3002,
      "activity_id": 4200401,
      "condition": 501,
      "pre_id": 0,
      "need": 4,
      "additional_parameter": [
        50103001,
        50103002,
        50103003,
        50103004,
        50104001,
        50104002,
        50104003,
        50104004,
        50105001,
        50105002,
        50105003,
        50105004,
        50103005,
        50103006,
        50104005,
        50105005
      ],
      "reward": [
        [
          1,
          200
        ]
      ]
    },
    "50102002": {
      "type": 3002,
      "activity_id": 4200401,
      "condition": 501,
      "pre_id": 0,
      "need": 8,
      "additional_parameter": [
        50103001,
        50103002,
        50103003,
        50103004,
        50104001,
        50104002,
        50104003,
        50104004,
        50105001,
        50105002,
        50105003,
        50105004,
        50103005,
        50103006,
        50104005,
        50105005
      ],
      "reward": [
        [
          2945,
          1
        ]
      ]
    },
    "50102003": {
      "type": 3002,
      "activity_id": 4200401,
      "condition": 501,
      "pre_id": 0,
      "need": 12,
      "additional_parameter": [
        50103001,
        50103002,
        50103003,
        50103004,
        50104001,
        50104002,
        50104003,
        50104004,
        50105001,
        50105002,
        50105003,
        50105004,
        50103005,
        50103006,
        50104005,
        50105005
      ],
      "reward": [
        [
          1,
          200
        ]
      ]
    },
    "50102004": {
      "type": 3002,
      "activity_id": 4200401,
      "condition": 501,
      "pre_id": 0,
      "need": 16,
      "additional_parameter": [
        50103001,
        50103002,
        50103003,
        50103004,
        50104001,
        50104002,
        50104003,
        50104004,
        50105001,
        50105002,
        50105003,
        50105004,
        50103005,
        50103006,
        50104005,
        50105005
      ],
      "reward": [
        [
          2200114,
          1
        ]
      ]
    },
    "50103001": {
      "type": 3002,
      "activity_id": 4200402,
      "condition": 422001,
      "pre_id": 0,
      "need": 1,
      "additional_parameter": [
        50101
      ],
      "reward": [
        [
          1,
          80
        ],
        [
          40414,
          5
        ],
        [
          40103,
          10
        ]
      ]
    },
    "50103002": {
      "type": 3002,
      "activity_id": 4200402,
      "condition": 422001,
      "pre_id": 0,
      "need": 1,
      "additional_parameter": [
        50102
      ],
      "reward": [
        [
          1,
          80
        ],
        [
          40414,
          5
        ],
        [
          40103,
          10
        ]
      ]
    },
    "50103003": {
      "type": 3002,
      "activity_id": 4200402,
      "condition": 422002,
      "pre_id": 0,
      "need": 5,
      "additional_parameter": {},
      "reward": [
        [
          1,
          80
        ],
        [
          40414,
          5
        ],
        [
          40103,
          10
        ]
      ]
    },
    "50103004": {
      "type": 3002,
      "activity_id": 4200402,
      "condition": 422002,
      "pre_id": 0,
      "need": 10,
      "additional_parameter": {},
      "reward": [
        [
          1,
          80
        ],
        [
          40414,
          5
        ],
        [
          40103,
          10
        ]
      ]
    },
    "50103005": {
      "type": 3002,
      "activity_id": 4200402,
      "condition": 422002,
      "pre_id": 0,
      "need": 13,
      "additional_parameter": {},
      "reward": [
        [
          1,
          80
        ],
        [
          40414,
          5
        ],
        [
          40103,
          10
        ]
      ]
    },
    "50103006": {
      "type": 3002,
      "activity_id": 4200402,
      "condition": 422002,
      "pre_id": 0,
      "need": 16,
      "additional_parameter": {},
      "reward": [
        [
          1,
          80
        ],
        [
          40414,
          5
        ],
        [
          40103,
          10
        ]
      ]
    },
    "50104001": {
      "type": 3002,
      "activity_id": 4200403,
      "condition": 422003,
      "pre_id": 0,
      "need": 3,
      "additional_parameter": {},
      "reward": [
        [
          1,
          50
        ],
        [
          40504,
          150
        ],
        [
          40602,
          20
        ]
      ]
    },
    "50104002": {
      "type": 3002,
      "activity_id": 4200403,
      "condition": 422003,
      "pre_id": 0,
      "need": 7,
      "additional_parameter": {},
      "reward": [
        [
          1,
          50
        ],
        [
          40504,
          150
        ],
        [
          40602,
          20
        ]
      ]
    },
    "50104003": {
      "type": 3002,
      "activity_id": 4200403,
      "condition": 422003,
      "pre_id": 0,
      "need": 13,
      "additional_parameter": {},
      "reward": [
        [
          1,
          50
        ],
        [
          40504,
          150
        ],
        [
          40602,
          20
        ]
      ]
    },
    "50104004": {
      "type": 3002,
      "activity_id": 4200403,
      "condition": 422003,
      "pre_id": 0,
      "need": 19,
      "additional_parameter": {},
      "reward": [
        [
          1,
          50
        ],
        [
          40504,
          150
        ],
        [
          40602,
          20
        ]
      ]
    },
    "50104005": {
      "type": 3002,
      "activity_id": 4200403,
      "condition": 422003,
      "pre_id": 0,
      "need": 25,
      "additional_parameter": {},
      "reward": [
        [
          1,
          50
        ],
        [
          40504,
          150
        ],
        [
          40602,
          20
        ]
      ]
    },
    "50105001": {
      "type": 3002,
      "activity_id": 4200404,
      "condition": 422004,
      "pre_id": 0,
      "need": 25,
      "additional_parameter": {},
      "reward": [
        [
          1,
          30
        ],
        [
          40104,
          20
        ],
        [
          40203,
          10
        ]
      ]
    },
    "50105002": {
      "type": 3002,
      "activity_id": 4200404,
      "condition": 422004,
      "pre_id": 0,
      "need": 100,
      "additional_parameter": {},
      "reward": [
        [
          1,
          30
        ],
        [
          41301,
          32
        ],
        [
          41002,
          15
        ]
      ]
    },
    "50105003": {
      "type": 3002,
      "activity_id": 4200404,
      "condition": 422004,
      "pre_id": 0,
      "need": 200,
      "additional_parameter": {},
      "reward": [
        [
          1,
          30
        ],
        [
          41302,
          16
        ],
        [
          40803,
          16
        ]
      ]
    },
    "50105004": {
      "type": 3002,
      "activity_id": 4200404,
      "condition": 422004,
      "pre_id": 0,
      "need": 400,
      "additional_parameter": {},
      "reward": [
        [
          1,
          30
        ],
        [
          40603,
          30
        ],
        [
          40504,
          20
        ]
      ]
    },
    "50105005": {
      "type": 3002,
      "activity_id": 4200404,
      "condition": 422004,
      "pre_id": 0,
      "need": 600,
      "additional_parameter": {},
      "reward": [
        [
          1,
          30
        ],
        [
          40701,
          20
        ],
        [
          22003,
          10
        ]
      ]
    },
    "50108002": {
      "type": 9,
      "activity_id": 4200408,
      "condition": 422001,
      "pre_id": 0,
      "need": 1,
      "additional_parameter": [
        50103
      ],
      "reward": [
        [
          14,
          1500
        ]
      ]
    },
    "150528": {
      "type": 402,
      "activity_id": 4220001,
      "condition": 422001,
      "pre_id": 0,
      "need": 1,
      "additional_parameter": [
        50104
      ],
      "reward": [
        [
          53999,
          60
        ]
      ]
    },
    "150529": {
      "type": 402,
      "activity_id": 4220001,
      "condition": 422002,
      "pre_id": 0,
      "need": 10,
      "additional_parameter": {},
      "reward": [
        [
          53999,
          60
        ]
      ]
    },
    "150530": {
      "type": 402,
      "activity_id": 4220001,
      "condition": 422002,
      "pre_id": 0,
      "need": 16,
      "additional_parameter": {},
      "reward": [
        [
          53999,
          80
        ]
      ]
    }
  },
  "activity_limited_tasks": [
    150528,
    150529,
    150530,
    50102001,
    50102002,
    50102003,
    50102004,
    50103001,
    50103002,
    50103003,
    50103004,
    50103005,
    50103006,
    50104001,
    50104002,
    50104003,
    50104004,
    50104005,
    50105001,
    50105002,
    50105003,
    50105004,
    50105005,
    50108002
  ],
  "wire_examples": {
    "sc_89701": "08b5870310c087031a0508e9071001",
    "cs_89702": "089dfd820210b587031a04080110041a040802100320e9072801",
    "sc_89703": "0800",
    "cs_89704": "089dfd820210c08703",
    "sc_89705": "0800",
    "cs_89706": "089dfd820210e907",
    "sc_89707": "080012040801100a",
    "cs_89708": "089dfd820210e907",
    "sc_89709": "0800"
  }
}
""".replace("\n", "\r\n")
